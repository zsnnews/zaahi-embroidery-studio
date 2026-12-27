"""Ink/Stitch engine adapter.

Writes the design plan as an Ink/Stitch-annotated SVG (inkstitch:* params on
each path) and runs Ink/Stitch's documented command-line exporter:

    inkstitch --extension=zip --format-pes=True design.svg > out.zip

The stitch coordinates come entirely from Ink/Stitch. pyembroidery then
reads the PES back so the rest of the pipeline (thread assignment, Brother
SE600 checks, preview data) is identical for both engines.

Parameter names were checked against the Ink/Stitch source
(lib/elements/fill_stitch.py, stroke.py, satin_column/).
"""
from __future__ import annotations

import io
import os
import shlex
import subprocess
import tempfile
import zipfile
from xml.sax.saxutils import quoteattr

import numpy as np

from . import geometry as G

NS = "http://inkstitch.org/namespace"


def available(cmd: str | None) -> bool:
    if not cmd:
        return False
    first = shlex.split(cmd)[0]
    return os.path.exists(first) or any(
        os.path.exists(os.path.join(p, first)) for p in os.environ.get("PATH", "").split(os.pathsep))


def _d_poly(poly):
    parts = []
    for p in G.polygons_of(poly):
        for ring in [p.exterior] + list(p.interiors):
            c = list(ring.coords)
            parts.append("M " + " L ".join(f"{x:.3f},{y:.3f}" for x, y in c) + " Z")
    return " ".join(parts)


def _d_line(points, closed=False):
    d = "M " + " L ".join(f"{x:.3f},{y:.3f}" for x, y in points)
    return d + (" Z" if closed else "")


def _nudge(hexc, k):
    """Distinct colour per applique step so Ink/Stitch emits a color change (machine stop)."""
    r, g, b = (int(hexc[i:i + 2], 16) for i in (1, 3, 5))
    b = (b + k) % 256 if b + k <= 255 else (b - k)
    return "#%02x%02x%02x" % (r, g, b)


def _attrs(d):
    return " ".join(f"inkstitch:{k}={quoteattr(str(v))}" for k, v in d.items())


def plan_to_svg(plan) -> tuple[str, list[dict]]:
    """Return (svg_text, blocks) where blocks lists the expected color blocks in order."""
    els, blocks = [], []
    last_key = None

    def block(thread, label, oid):
        nonlocal last_key
        key = (thread["hex"], label)
        if key != last_key or label:
            blocks.append({"thread": thread, "label": label, "objects": []})
            last_key = key
        blocks[-1]["objects"].append(oid)

    for i, o in enumerate(plan["objects"]):
        s, col, k = o["settings"], o["thread"]["hex"], o["kind"]
        oid = f"{o['id']}"
        if k == "fill":
            block(o["thread"], "", oid)
            und = s.get("underlay", "edge+tatami")
            a = {"fill_method": "tatami_fill", "angle": round(s["angle"], 2),
                 "row_spacing_mm": s["density_mm"], "max_stitch_length_mm": s["stitch_length_mm"],
                 "expand_mm": s["pull_comp_mm"], "fill_underlay": und != "none",
                 "fill_underlay_angle": round(s["angle"] + 90, 2), "fill_underlay_row_spacing_mm": 2.0,
                 "fill_underlay_inset_mm": 0.6, "staggers": 4}
            els.append(f'<path id="{oid}" d="{_d_poly(o["region"])}" style="fill:{col};stroke:none;fill-rule:evenodd" {_attrs(a)}/>')
        elif k in ("satin", "zigzag"):
            block(o["thread"], "", oid)
            branches = o["branches"]
            for j, b in enumerate(branches):
                w = float(np.median(b["widths"])) if b["widths"] else 1.0
                if k == "satin":
                    a = {"satin_column": True, "zigzag_spacing_mm": s["density_mm"],
                         "pull_compensation_mm": s["pull_comp_mm"],
                         "center_walk_underlay": s.get("underlay") != "none",
                         "contour_underlay": s.get("underlay") != "none" and w >= 1.6}
                else:
                    w = w if o["width_median_mm"] <= 7 else s["width_mm"]
                    a = {"stroke_method": "zigzag_stitch", "zigzag_spacing_mm": s["density_mm"]}
                els.append(f'<path id="{oid}_b{j}" d="{_d_line(b["points"], b["closed"])}" '
                           f'style="fill:none;stroke:{col};stroke-width:{max(w, 0.6):.3f}" {_attrs(a)}/>')
        elif k == "running":
            block(o["thread"], "", oid)
            reps = int(s.get("repeats", 1))
            a = {"stroke_method": "running_stitch", "running_stitch_length_mm": s["stitch_length_mm"],
                 "bean_stitch_repeats": 1 if reps >= 3 else 0}
            lines = ([(b["points"], b["closed"]) for b in o["branches"]] if o["width_median_mm"] <= 1.5 and o["branches"]
                     else [(list(r.coords), True) for p in G.polygons_of(o["region"]) for r in [p.exterior] + list(p.interiors)])
            for j, (pts, closed) in enumerate(lines):
                els.append(f'<path id="{oid}_r{j}" d="{_d_line(pts, closed)}" style="fill:none;stroke:{col};stroke-width:0.2" {_attrs(a)}/>')
        elif k == "applique":
            bw = s["border_width_mm"]
            block(o["thread"], "placement", oid)
            run = {"stroke_method": "running_stitch", "running_stitch_length_mm": 2.5}
            els.append(f'<path id="{oid}_place" d="{_d_poly(o["region"])}" style="fill:none;stroke:{_nudge(col, 1)};stroke-width:0.2" {_attrs(run)}/>')
            block(o["thread"], "tack-down", oid)
            tack = o["region"].buffer(-s["tackdown_inset_mm"], join_style=2)
            els.append(f'<path id="{oid}_tack" d="{_d_poly(tack)}" style="fill:none;stroke:{_nudge(col, 2)};stroke-width:0.2" {_attrs(run)}/>')
            block(o["thread"], "", oid)
            cover = o["region"].buffer(-(bw / 2 - 0.4), join_style=2)
            sat = {"satin_column": True, "zigzag_spacing_mm": s["density_mm"], "center_walk_underlay": True}
            for j, p in enumerate(G.polygons_of(cover)):
                for r_i, ring in enumerate([p.exterior] + list(p.interiors)):
                    els.append(f'<path id="{oid}_cov{j}_{r_i}" d="{_d_line(list(ring.coords), True)}" '
                               f'style="fill:none;stroke:{col};stroke-width:{bw:.3f}" {_attrs(sat)}/>')
    svg = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="{NS}" '
           'width="120mm" height="120mm" viewBox="-60 -60 120 120">\n'
           '<g id="design">\n' + "\n".join(els) + "\n</g>\n</svg>\n")
    return svg, blocks


def build_pattern(plan, settings):
    import pyembroidery as pe

    cmd = settings["inkstitch_cmd"]
    svg, blocks = plan_to_svg(plan)
    with tempfile.TemporaryDirectory(prefix="zes_ink_") as td:
        src = os.path.join(td, "design.svg")
        with open(src, "w", encoding="utf-8") as f:
            f.write(svg)
        args = shlex.split(cmd) + ["--extension=zip", "--format-pes=True", src]
        proc = subprocess.run(args, capture_output=True, timeout=settings.get("inkstitch_timeout", 180),
                              cwd=settings.get("inkstitch_cwd") or None, env={**os.environ, **settings.get("inkstitch_env", {})})
        if proc.returncode != 0 or not proc.stdout:
            tail = proc.stderr.decode("utf-8", "replace")[-600:]
            raise RuntimeError(f"Ink/Stitch failed (exit {proc.returncode}): {tail}")
        zf = zipfile.ZipFile(io.BytesIO(proc.stdout))
        pes_name = next((n for n in zf.namelist() if n.lower().endswith(".pes")), None)
        if not pes_name:
            raise RuntimeError("Ink/Stitch produced no PES file.")
        pes_path = os.path.join(td, "ink.pes")
        with open(pes_path, "wb") as f:
            f.write(zf.read(pes_name))
        pat = pe.read(pes_path)
    if pat is None:
        raise RuntimeError("Ink/Stitch output could not be read.")
    # Put our chosen Brother threads (and applique step labels) on the blocks.
    if len(pat.threadlist) == len(blocks):
        for t, b in zip(pat.threadlist, blocks):
            t.set_hex_color(b["thread"]["hex"])
            t.description = b["thread"]["name"] + (f" ({b['label']})" if b["label"] else "")
            t.catalog_number = b["thread"].get("catalog", "")
            t.brand = "Brother"
    return pat, blocks
