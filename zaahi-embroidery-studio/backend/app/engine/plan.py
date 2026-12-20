"""Design plan: turns an analysed project + visitor settings into a list of
stitch objects in millimetres, in sewing order, with resolved stitch types.

Both engines (native and Ink/Stitch) work from this same plan.
"""
from __future__ import annotations

import copy

import numpy as np
from shapely.geometry import LineString, MultiPolygon, Polygon
from shapely.ops import unary_union

from .threads import thread_by_hex

KINDS = ("fill", "satin", "running", "zigzag", "applique")

DEFAULTS = {
    "fill": {"angle": 45.0, "density_mm": 0.40, "stitch_length_mm": 3.0, "underlay": "edge+tatami",
             "pull_comp_mm": 0.20},
    "satin": {"density_mm": 0.40, "underlay": "auto", "pull_comp_mm": 0.20},
    "running": {"stitch_length_mm": 2.5, "repeats": 1},
    "zigzag": {"density_mm": 1.20, "width_mm": 2.0},
    "applique": {"border_width_mm": 3.0, "density_mm": 0.45, "tackdown_inset_mm": 0.6},
}

LIMITS = {
    "angle": (-180, 180), "density_mm": (0.25, 3.0), "stitch_length_mm": (1.0, 7.0),
    "pull_comp_mm": (0.0, 1.0), "repeats": (1, 3), "width_mm": (0.8, 6.0),
    "border_width_mm": (1.5, 6.0), "tackdown_inset_mm": (0.2, 2.0),
}


def clamp_settings(s: dict) -> dict:
    out = {}
    for k, v in (s or {}).items():
        if k in LIMITS and v is not None:
            lo, hi = LIMITS[k]
            try:
                v = float(v)
            except (TypeError, ValueError):
                continue
            out[k] = int(round(min(hi, max(lo, v)))) if k == "repeats" else min(hi, max(lo, v))
        elif k in ("underlay", "kind") and isinstance(v, str):
            out[k] = v[:24]
    return out


def auto_kind(obj: dict, scale: float) -> str:
    m = obj["metrics"]
    med = m["width_median_px"] * scale
    p90 = m["width_p90_px"] * scale
    band = m.get("band_ratio", 1.0)
    if med < 0.9:
        return "running"
    if p90 <= 7.0 and 0.55 <= band <= 1.7:
        return "satin"
    return "fill"


def satin_fits(region, branches, pull_comp: float = 0.2) -> bool:
    """Would satin columns along the skeleton stay inside the shape and cover it?

    Satin uses one width per column (Ink/Stitch). On shapes with serifs,
    flares or blocky corners the skeleton branches point into the corners and
    the columns spill outside the outline or leave gaps. Those shapes are
    sewn better, and at their true size, as tatami fill.
    """
    if region.is_empty or region.area <= 0 or not branches:
        return False
    cols = []
    for b in branches:
        if len(b["points"]) < 2:
            continue
        w = float(np.median(b["widths"])) if b["widths"] else 1.0
        cols.append(LineString(b["points"]).buffer(w / 2 + pull_comp / 2, cap_style=2, join_style=2))
    if not cols:
        return False
    fp = unary_union(cols)
    overflow = fp.difference(region.buffer(0.3)).area / region.area
    gaps = region.difference(fp.buffer(0.2)).area / region.area
    return overflow <= 0.06 and gaps <= 0.12


def design_transform(project: dict):
    """px -> mm. Returns (scale, cx, cy, width_mm, height_mm)."""
    bx = project["analysis"]["art_bbox"]
    w_px, h_px = max(1e-6, bx[2] - bx[0]), max(1e-6, bx[3] - bx[1])
    size = project.get("design", {})
    width_mm = float(size.get("width_mm") or 0)
    height_mm = float(size.get("height_mm") or 0)
    if width_mm > 0:
        scale = width_mm / w_px
    elif height_mm > 0:
        scale = height_mm / h_px
    else:
        scale = 90.0 / max(w_px, h_px)
    return scale, (bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2, w_px * scale, h_px * scale


def _poly_mm(poly_json, scale, cx, cy):
    polys = []
    for rings in poly_json:
        ext = [((x - cx) * scale, (y - cy) * scale) for x, y in rings[0]]
        holes = [[((x - cx) * scale, (y - cy) * scale) for x, y in r] for r in rings[1:]]
        p = Polygon(ext, holes)
        if not p.is_valid:
            p = p.buffer(0)
        if not p.is_empty:
            polys.append(p)
    if not polys:
        return Polygon()
    return polys[0] if len(polys) == 1 else MultiPolygon([g for p in polys for g in (p.geoms if hasattr(p, "geoms") else [p])])


def thread_for(project: dict, obj: dict) -> dict:
    edits = project.get("edits", {}).get(obj["id"], {})
    if edits.get("thread_hex"):
        return thread_by_hex(edits["thread_hex"])
    for c in project["analysis"]["colors"]:
        if c["index"] == obj["color_index"]:
            return c.get("thread_override") or c["thread"]
    return thread_by_hex(obj["source_hex"])


def build_plan(project: dict) -> dict:
    scale, cx, cy, wmm, hmm = design_transform(project)
    objs = {o["id"]: o for o in project["analysis"]["objects"]}
    order = project.get("order") or [o["id"] for o in project["analysis"]["objects"]]
    plan_objects = []
    for oid in order:
        o = objs.get(oid)
        if not o:
            continue
        edits = project.get("edits", {}).get(oid, {})
        if edits.get("enabled") is False:
            continue
        kind = edits.get("kind") or "auto"
        resolved = auto_kind(o, scale) if kind == "auto" else kind
        if resolved not in KINDS:
            resolved = "fill"
        settings = copy.deepcopy(DEFAULTS[resolved])
        settings.update({k: v for k, v in clamp_settings(edits.get("settings", {})).items() if k in settings})
        branches = []
        for b in o["branches"]:
            branches.append({
                "points": [((x - cx) * scale, (y - cy) * scale) for x, y in b["points"]],
                "widths": [w * scale for w in b["widths"]],
                "closed": b["closed"],
            })
        region = _poly_mm(o["polygons"], scale, cx, cy)
        if kind == "auto" and resolved == "satin" and not satin_fits(region, branches):
            resolved = "fill"
            settings = copy.deepcopy(DEFAULTS["fill"])
            settings.update({k: v for k, v in clamp_settings(edits.get("settings", {})).items() if k in settings})
        plan_objects.append({
            "id": oid, "name": edits.get("name") or o["name"], "kind": resolved, "auto": kind == "auto",
            "settings": settings, "thread": thread_for(project, o),
            "region": region, "branches": branches,
            "width_median_mm": o["metrics"]["width_median_px"] * scale,
        })
    return {"scale": scale, "width_mm": wmm, "height_mm": hmm, "objects": plan_objects}
