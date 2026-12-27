"""Native digitizing engine (pure Python: shapely + pyembroidery).

Produces real stitch coordinates for tatami fill, satin, running/bean,
open zigzag and three-step applique, with underlay, pull compensation and
lock stitches. Used when Ink/Stitch is not installed, and as a fallback.
"""
from __future__ import annotations

import math

import numpy as np
from shapely.geometry import LineString

from . import geometry as G


def _nearest_order(items, start, get_ends):
    """Greedy nearest-neighbour ordering; items may be reversed."""
    remaining = list(items)
    pos = start
    out = []
    while remaining:
        best = None
        for i, it in enumerate(remaining):
            a, b = get_ends(it)
            for rev, p in ((False, a), (True, b)):
                d = math.dist(pos, p) if pos is not None else 0.0
                if best is None or d < best[0]:
                    best = (d, i, rev)
        _, i, rev = best
        it = remaining.pop(i)
        out.append((it, rev))
        pos = get_ends(it)[0 if rev else 1]
    return out


def _rings(region):
    rings = []
    for p in G.polygons_of(region):
        rings.append(list(p.exterior.coords))
        rings.extend(list(r.coords) for r in p.interiors)
    return rings


def object_runs(obj, start=None):
    """Return a list of 'runs' for one object, in sewing order.

    Each run is a list of (x, y) mm points sewn as continuous stitches. Between
    runs the builder travels (short stitch inside the shape) or jumps.
    The list is grouped into steps: [(label, [runs])]. Applique uses three
    steps with a machine stop between them; other kinds use one step.
    """
    k, s, region = obj["kind"], obj["settings"], obj["region"]

    if k == "fill":
        runs = []
        grown = region.buffer(s["pull_comp_mm"], join_style=2) if s["pull_comp_mm"] > 0 else region
        und = s.get("underlay", "edge+tatami")
        for poly in G.polygons_of(region):
            if "edge" in und:
                inner = poly.buffer(-0.5, join_style=2)
                for p in G.polygons_of(inner):
                    for ring in [p.exterior] + list(p.interiors):
                        if ring.length > 2:
                            runs.append(G.run_path(list(ring.coords), 2.5))
            if "tatami" in und:
                inner = poly.buffer(-0.8, join_style=2)
                for p in G.polygons_of(inner):
                    runs.extend(G.row_fill(p, s["angle"] + 90, 2.0, 3.5, stagger=1))
        for poly in G.polygons_of(grown):
            runs.extend(G.row_fill(poly, s["angle"], s["density_mm"], s["stitch_length_mm"], stagger=4))
        return [("fill", runs)]

    if k in ("satin", "zigzag"):
        runs = []
        branches = obj["branches"]
        if k == "zigzag" and (not branches or obj["width_median_mm"] > 7):
            branches = [{"points": r, "widths": [s["width_mm"]] * len(r), "closed": True}
                        for r in _rings(region.buffer(-s["width_mm"] / 2, join_style=2))]
        ordered = _nearest_order(branches, start, lambda b: (b["points"][0], b["points"][-1]))
        for b, rev in ordered:
            pts = b["points"][::-1] if rev else b["points"]
            ws = b["widths"][::-1] if rev else b["widths"]
            if k == "zigzag":
                width = [s["width_mm"]] * len(ws) if obj["width_median_mm"] > 7 else ws
                st, _ = G.satin_path(pts, width, s["density_mm"], 0.0, closed=b["closed"], extend=not b["closed"])
                if st:
                    runs.append(st)
                continue
            st, (left, right) = G.satin_path(pts, ws, s["density_mm"], s["pull_comp_mm"], closed=b["closed"])
            if not st:
                continue
            w = float(np.median(ws)) if ws else 1.0
            und = s.get("underlay", "auto")
            if und != "none":
                if w >= 1.6 and und in ("auto", "edge", "center+edge"):
                    inset = min(0.45, 0.2 * w / max(w, 1e-6) + 0.25)
                    l_in = G.offset_rail(left, right, inset * 0.5)
                    r_in = G.offset_rail(right, left, inset * 0.5)
                    und_pts = G.run_path(l_in, 2.0) + G.run_path(r_in[::-1], 2.0)[1:]
                    if und == "center+edge" or (und == "auto" and w >= 3.0):
                        center = G.offset_rail(left, right, 0.5)
                        und_pts = G.run_path(center, 2.5) + G.run_path(center[::-1], 2.5)[1:] + und_pts[1:]
                    runs.append(und_pts + [st[0]])
                else:
                    center = G.offset_rail(left, right, 0.5)
                    runs.append(G.run_path(center, 2.0) + G.run_path(center[::-1], 2.0)[1:] + [st[0]])
            runs.append(st)
        return [(k, runs)]

    if k == "running":
        reps = int(s.get("repeats", 1))
        if obj["width_median_mm"] <= 1.5 and obj["branches"]:
            items = obj["branches"]
            ordered = _nearest_order(items, start, lambda b: (b["points"][0], b["points"][-1]))
            runs = [G.run_path(b["points"][::-1] if rev else b["points"], s["stitch_length_mm"], reps, b["closed"])
                    for b, rev in ordered]
        else:
            runs = [G.run_path(r, s["stitch_length_mm"], reps) for r in _rings(region)]
        return [("running", [r for r in runs if len(r) > 1])]

    if k == "applique":
        rings = _rings(region)
        placement = [G.run_path(r, 2.5) for r in rings]
        tack = [G.run_path(r, 2.0) for r in _rings(region.buffer(-s["tackdown_inset_mm"], join_style=2))]
        bw = s["border_width_mm"]
        cover = []
        for r in _rings(region.buffer(-(bw / 2 - 0.4), join_style=2)):
            st, (left, right) = G.satin_path(r, [bw] * len(r), s["density_mm"], 0.2, closed=True, extend=False)
            if st:
                center = G.offset_rail(left, right, 0.5)
                cover.append(G.run_path(center, 2.5) + [st[0]])
                cover.append(st)
        return [("applique-placement", placement), ("applique-tackdown", tack), ("applique-cover", cover)]

    return [(k, [])]


def build_pattern(plan, settings):
    """Assemble all objects into a pyembroidery EmbPattern (0.1 mm units)."""
    import pyembroidery as pe

    pat = pe.EmbPattern()
    trim_mm = settings.get("trim_jump_mm", 0)
    jump_min = settings.get("jump_min_mm", 3.0)
    pos = None
    blocks = []
    cur_thread = None
    block_index = -1

    def new_block(thread, label):
        nonlocal block_index, cur_thread
        if block_index >= 0:
            pat.add_command(pe.COLOR_CHANGE)
        t = pe.EmbThread()
        t.set_hex_color(thread["hex"])
        t.description = thread["name"] if not label else f"{thread['name']} ({label})"
        t.catalog_number = thread.get("catalog", "")
        t.brand = thread.get("brand", "Brother")
        pat.add_thread(t)
        block_index += 1
        cur_thread = (thread["hex"], label)
        blocks.append({"thread": thread, "label": label, "objects": []})

    def stitch(p):
        nonlocal pos
        pat.add_stitch_absolute(pe.STITCH, p[0] * 10, p[1] * 10)
        pos = p

    for obj in plan["objects"]:
        steps = object_runs(obj, start=pos)
        for label, runs in steps:
            runs = [r for r in runs if len(r) >= 2]
            if not runs:
                continue
            step_label = {"applique-placement": "placement", "applique-tackdown": "tack-down"}.get(label, "")
            key = (obj["thread"]["hex"], step_label)
            if cur_thread != key or step_label:
                new_block(obj["thread"], step_label)
            blocks[-1]["objects"].append(obj["id"])
            first = True
            for run in runs:
                a = run[0]
                if pos is not None:
                    d = math.dist(pos, a)
                    inside = d < 12 and G.path_inside(pos, a, obj["region"], 0.4)
                    if first or (d >= jump_min and not inside):
                        if pos is not None and not first:
                            for t in G.tie(pos, run[0] if len(run) else pos)[1:3]:
                                stitch(t)
                        if d > 0.05:
                            if trim_mm and d >= trim_mm:
                                pat.add_command(pe.TRIM)
                            pat.add_stitch_absolute(pe.JUMP, a[0] * 10, a[1] * 10)
                            pos = a
                        for t in G.tie(a, run[1]):
                            stitch(t)
                    elif d > 0.25:
                        for p in G.split_line(pos, a, 2.5):
                            stitch(p)
                else:
                    pat.add_stitch_absolute(pe.JUMP, a[0] * 10, a[1] * 10)
                    pos = a
                    for t in G.tie(a, run[1]):
                        stitch(t)
                first = False
                last = pos
                for p in run[1:]:
                    if math.dist(last, p) >= 0.25:
                        stitch(p)
                        last = p
            # Tie off at the end of every object step.
            if pos is not None:
                prev = runs[-1][-2] if len(runs[-1]) >= 2 else pos
                for t in G.tie(pos, prev)[1:]:
                    stitch(t)
    pat.add_command(pe.END)
    return pat, blocks
