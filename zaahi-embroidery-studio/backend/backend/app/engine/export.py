"""PES export, Brother SE600 validation, statistics, preview data and renders."""
from __future__ import annotations

import io
import math
import os
import struct
import tempfile

import pyembroidery as pe

SE600 = {
    "id": "brother-se600",
    "name": "Brother SE600",
    "format": "PES",
    "field_mm": [100.0, 100.0],          # 4 x 4 in hoop
    "max_stitch_mm": 12.1,               # longer stitches are split by the writer
    "max_speed_spm": 710,
    "planning_speed_spm": 360,           # matches the SE600 on-screen time (measured: 1,814 st = 5 min)
    "has_thread_trimmer": False,         # SE600 has no automatic trimmer
    "pes_version": 6,
}


def _commands(pat):
    for x, y, c in pat.stitches:
        yield x, y, c & pe.COMMAND_MASK


def center_pattern(pat):
    minx, miny, maxx, maxy = pat.bounds()
    dx, dy = -(minx + maxx) / 2.0, -(miny + maxy) / 2.0
    pat.translate(dx, dy)
    return pat


def origin_top_left(pat):
    """Move the design so its stitch bounding box starts at (0, 0).

    ROOT CAUSE of the SE600 half-size bug: the PEC stitch stream is relative
    to the point where stitching starts (0, 0). Brother files (e.g. a working
    PE-Design file) put that origin at the design's top-left corner, so every
    coordinate is positive. pyembroidery encodes from wherever the pattern's
    (0, 0) is; the studio had centered the design on (0, 0), so half of the
    coordinates were negative. The SE600 keeps only the positive quadrant:
    half the width, half the height, drawn in the top-left of the red box.
    """
    minx, miny, _, _ = pat.bounds()
    pat.translate(-minx, -miny)
    return pat


def write_pes(pat, profile=SE600) -> bytes:
    max_units = int(profile["max_stitch_mm"] * 10)
    # Deep copy: pyembroidery's copy() shares the stitch records, so moving
    # the copy would also move the caller's (centered) preview pattern.
    src = pat
    pat = pe.EmbPattern()
    pat.stitches = [list(s) for s in src.stitches]
    pat.threadlist = src.threadlist[:]
    pat.extras.update(src.extras)
    origin_top_left(pat)
    with tempfile.TemporaryDirectory(prefix="zes_pes_") as td:
        path = os.path.join(td, "design.pes")
        pe.write_pes(pat, path, {"version": profile["pes_version"], "max_stitch": max_units,
                                 "max_jump": max_units, "trims": True})
        with open(path, "rb") as f:
            data = f.read()
    # Brother machines read size/placement from the PES block too: center it.
    from . import machine_check
    return machine_check.center_pes_section(data)


def read_pes(data: bytes):
    with tempfile.TemporaryDirectory(prefix="zes_pes_") as td:
        path = os.path.join(td, "check.pes")
        with open(path, "wb") as f:
            f.write(data)
        return pe.read(path)


def size_tolerances(requested: dict):
    """Allowed difference between requested and actual stitched size (mm).

    The dimension the customer typed is held to +-0.5 mm (the size lock
    regenerates stitches until it fits). The other dimension follows the
    artwork's proportions; stitching can differ slightly from the art (a thin
    line is sewn on its center, very sharp tips round off), so it allows
    +-0.5 mm or 5 %, whichever is larger. A 50 % size error always fails.
    """
    tol = {}
    for k in ("width", "height"):
        r = requested[f"{k}_mm"]
        tol[k] = 0.5 if requested.get("controlling") == k else max(0.5, 0.05 * r)
    return tol


def validate_pes(data: bytes, profile=SE600, requested: dict | None = None) -> dict:
    """Re-read the written file and check it against the machine profile.

    requested = {"width_mm", "height_mm", "controlling": "width"|"height"} adds
    the size verification (requested vs. actual machine-read stitch size).
    """
    from . import machine_check
    errors, warnings, checks = [], [], []

    def check(ok, label, detail="", warn=False):
        checks.append({"label": label, "ok": bool(ok), "detail": detail, "level": "warning" if warn else "error"})
        if not ok:
            (warnings if warn else errors).append(f"{label}{': ' + detail if detail else ''}")

    check(data[:4] == b"#PES", "PES header", data[:8].decode("latin-1", "replace"))
    pec_ok = False
    if len(data) > 12:
        pec_off = struct.unpack("<I", data[8:12])[0]
        pec_ok = 0 < pec_off < len(data) - 3 and data[pec_off:pec_off + 3] == b"LA:"
    check(pec_ok, "PEC machine block present (read by Brother machines)")

    pat = read_pes(data) if data[:4] == b"#PES" else None
    check(pat is not None, "File re-reads with pyembroidery")
    if pat is None:
        return {"valid": False, "errors": errors, "warnings": warnings, "checks": checks}

    stitches = [(x, y) for x, y, c in _commands(pat) if c == pe.STITCH]
    check(len(stitches) > 0, "Contains stitches", f"{len(stitches)} stitches")
    minx, miny, maxx, maxy = pat.bounds()
    w_mm, h_mm = (maxx - minx) / 10.0, (maxy - miny) / 10.0
    fw, fh = profile["field_mm"]
    check(w_mm <= fw + 0.05 and h_mm <= fh + 0.05, "Fits the 4 x 4 in (100 x 100 mm) field",
          f"{w_mm:.1f} x {h_mm:.1f} mm")
    half = fw * 5 + 0.5
    cx, cy = (minx + maxx) / 2, (miny + maxy) / 2
    inside = all(-half <= x - cx <= half and -half <= y - cy <= half for x, y, _ in pat.stitches)
    check(inside, "All stitches inside the 100 x 100 mm hoop when centered")

    longest, prev, short = 0.0, None, 0
    for x, y, c in _commands(pat):
        if c == pe.STITCH and prev is not None:
            d = math.hypot(x - prev[0], y - prev[1]) / 10.0
            longest = max(longest, d)
            if 0 < d < 0.3:
                short += 1
        if c in (pe.STITCH, pe.JUMP):
            prev = (x, y)
    check(longest <= profile["max_stitch_mm"] + 0.05, "Stitch lengths within machine limit",
          f"longest {longest:.1f} mm")
    changes = sum(1 for _, _, c in _commands(pat) if c == pe.COLOR_CHANGE)
    check(len(pat.threadlist) == changes + 1, "Color changes match thread list",
          f"{len(pat.threadlist)} threads, {changes} changes")
    ends = [c for _, _, c in _commands(pat)][-1:] == [pe.END]
    check(ends, "File ends with an END command")
    # --- machine-view verification: read the PEC stitch stream independently ---
    mv = None
    try:
        mv = machine_check.read(data)
    except machine_check.PecError as e:
        check(False, "Machine reads the stitch data", str(e))
    if mv:
        check(mv["ended"], "Machine reads the stitch data to the end",
              f"{mv['stitches']} stitches, {mv['jumps']} jumps, {mv['color_changes']} color changes")
        check(mv["stitches"] == len(stitches), "Machine-read stitch count matches the design",
              f"{mv['stitches']} vs {len(stitches)}")
        check(abs(mv["header_w_mm"] - mv["width_mm"]) <= 0.3 and abs(mv["header_h_mm"] - mv["height_mm"]) <= 0.3,
              "Stored size matches the stitch data",
              f"header {mv['header_w_mm']:.1f} x {mv['header_h_mm']:.1f} mm, stitches {mv['width_mm']:.1f} x {mv['height_mm']:.1f} mm")
        ps = machine_check.read_pes_section(data) if data[:8] == b"#PES0060" else None
        if data[:8] == b"#PES0060":
            check(ps is not None, "PES design block present")
        if ps:
            ok_ps = (abs(ps["width_mm"] - mv["width_mm"]) <= 0.3 and abs(ps["height_mm"] - mv["height_mm"]) <= 0.3
                     and abs(ps["center_mm"][0]) <= 0.5 and abs(ps["center_mm"][1]) <= 0.5
                     and ps["extents"][2] - ps["extents"][0] == ps["size"][0] and ps["extents"][2] > ps["extents"][0])
            check(ok_ps, "PES design block centered with the same size (used by the SE600 edit screen)",
                  f"{ps['width_mm']:.1f} x {ps['height_mm']:.1f} mm, center {ps['center_mm'][0]:+.1f}, {ps['center_mm'][1]:+.1f}, "
                  f"extents {ps['extents'][0]}..{ps['extents'][2]}")
        # The SE600 only keeps stitches at or right/below the stream origin.
        check(abs(mv["min_x_mm"]) <= 0.05 and abs(mv["min_y_mm"]) <= 0.05,
              "Stitch data starts at the design's top-left corner (Brother origin; prevents half-size/clipping)",
              f"x {mv['min_x_mm']:.1f} to {mv['max_x_mm']:.1f}, y {mv['min_y_mm']:.1f} to {mv['max_y_mm']:.1f} mm")
        check(mv["width_mm"] <= fw + 0.05 and mv["height_mm"] <= fh + 0.05,
              "Machine-read design fits the 100 x 100 mm field",
              f"{mv['width_mm']:.1f} x {mv['height_mm']:.1f} mm")
    size_check = None
    if mv and requested:
        tol = size_tolerances(requested)
        dw = mv["width_mm"] - requested["width_mm"]
        dh = mv["height_mm"] - requested["height_mm"]
        ok = abs(dw) <= tol["width"] and abs(dh) <= tol["height"]
        size_check = {"requested_width_mm": round(requested["width_mm"], 1), "requested_height_mm": round(requested["height_mm"], 1),
                      "actual_width_mm": round(mv["width_mm"], 1), "actual_height_mm": round(mv["height_mm"], 1),
                      "width_diff_mm": round(dw, 1), "height_diff_mm": round(dh, 1),
                      "tolerance_mm": {k: round(v, 1) for k, v in tol.items()},
                      "controlling": requested.get("controlling"), "status": "PASS" if ok else "FAIL"}
        check(ok, "Exported size matches requested size",
              f"requested {requested['width_mm']:.1f} x {requested['height_mm']:.1f} mm, "
              f"PES {mv['width_mm']:.1f} x {mv['height_mm']:.1f} mm")
    check(short <= max(20, 0.03 * len(stitches)), "Few very short stitches (< 0.3 mm)", f"{short} short", warn=True)
    area_cm2 = max(0.01, w_mm * h_mm / 100.0)
    check(len(stitches) / area_cm2 < 1600, "Overall density reasonable",
          f"{len(stitches) / area_cm2:.0f} stitches per cm² of bounding box", warn=True)
    return {"valid": not errors, "errors": errors, "warnings": warnings, "checks": checks,
            "pattern": pat, "dims_mm": [round(w_mm, 1), round(h_mm, 1)],
            "machine_view": mv, "size_check": size_check}


def stats(pat, blocks, profile=SE600) -> dict:
    n_st, n_jump, n_trim, long_jumps = 0, 0, 0, 0
    per_block, bi = [0], 0
    prev = None
    for x, y, c in _commands(pat):
        if c == pe.STITCH:
            n_st += 1
            per_block[bi] += 1
        elif c == pe.JUMP:
            n_jump += 1
            if prev and math.hypot(x - prev[0], y - prev[1]) > 50:
                long_jumps += 1
        elif c == pe.TRIM:
            n_trim += 1
        elif c == pe.COLOR_CHANGE:
            bi += 1
            per_block.append(0)
        if c in (pe.STITCH, pe.JUMP):
            prev = (x, y)
    minx, miny, maxx, maxy = pat.bounds()
    changes = len(per_block) - 1
    # The SE600 counts every needle movement record (stitches + jumps/trims)
    # and times the design from that count.
    machine_count = n_st + n_jump
    try:
        from . import machine_check
        mv = machine_check.read(write_pes(pat, profile))
        machine_count = mv["stitches"] + mv["jumps"] + mv["trims"]
    except Exception:
        pass
    sew_min = machine_count / profile["planning_speed_spm"]
    total_min = sew_min + changes * 0.75
    threads = []
    for i, t in enumerate(pat.threadlist):
        b = blocks[i] if i < len(blocks) else {}
        threads.append({"step": i + 1, "hex": t.hex_color(), "name": t.description,
                        "catalog": str(t.catalog_number or ""), "label": b.get("label", ""),
                        "objects": b.get("objects", []), "stitches": per_block[i] if i < len(per_block) else 0})
    return {
        "stitch_count": n_st, "machine_stitch_count": machine_count, "jump_count": n_jump, "trim_count": n_trim, "color_changes": changes,
        "manual_trims_estimate": long_jumps,
        "width_mm": round((maxx - minx) / 10, 1), "height_mm": round((maxy - miny) / 10, 1),
        "width_in": round((maxx - minx) / 254, 2), "height_in": round((maxy - miny) / 254, 2),
        "threads": threads,
        "time_estimate_min": round(total_min, 1),
        "time_basis": (f"{profile['planning_speed_spm']} stitches/min, the rate the SE600 uses for its own time display, "
                       "45 s per color change"),
    }


def preview_data(pat) -> list[dict]:
    """Exact needle positions from the PES, grouped by color, split at jumps (mm)."""
    blocks = []
    cur = {"runs": [[]]}
    blocks.append(cur)
    for x, y, c in _commands(pat):
        if c == pe.STITCH:
            cur["runs"][-1].extend([round(x / 10, 2), round(y / 10, 2)])
        elif c in (pe.JUMP, pe.TRIM):
            if cur["runs"][-1]:
                cur["runs"].append([])
            if c == pe.JUMP:
                cur.setdefault("jumps", 0)
                cur["jumps"] += 1
        elif c == pe.COLOR_CHANGE:
            cur = {"runs": [[]]}
            blocks.append(cur)
    for i, b in enumerate(blocks):
        b["runs"] = [r for r in b["runs"] if len(r) >= 4]
        t = pat.threadlist[i] if i < len(pat.threadlist) else None
        b["hex"] = t.hex_color() if t else "#000000"
        b["name"] = t.description if t else ""
    return blocks


def render_png(pat, px_per_mm=8, background=(255, 255, 255), margin_mm=4) -> bytes:
    """Thread-style render of the real stitch data (used in spec sheets)."""
    import cairocffi as cairo
    minx, miny, maxx, maxy = pat.bounds()
    w = int(((maxx - minx) / 10 + 2 * margin_mm) * px_per_mm)
    h = int(((maxy - miny) / 10 + 2 * margin_mm) * px_per_mm)
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, max(1, w), max(1, h))
    ctx = cairo.Context(surf)
    ctx.set_source_rgb(*(v / 255 for v in background))
    ctx.paint()
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)

    def tx(x, y):
        return ((x - minx) / 10 + margin_mm) * px_per_mm, ((y - miny) / 10 + margin_mm) * px_per_mm

    for b in preview_data(pat):
        r, g, bl = (int(b["hex"][i:i + 2], 16) / 255 for i in (1, 3, 5))
        for layer, (lw, shade) in enumerate(((0.42, 0.62), (0.28, 1.0), (0.10, 1.25))):
            ctx.set_line_width(lw * px_per_mm)
            ctx.set_source_rgba(min(1, r * shade + (0.08 if layer == 2 else 0)), min(1, g * shade + (0.08 if layer == 2 else 0)),
                                min(1, bl * shade + (0.08 if layer == 2 else 0)), 0.95 if layer < 2 else 0.5)
            for run in b["runs"]:
                pts = list(zip(run[0::2], run[1::2]))
                for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                    ctx.move_to(*tx(x0 * 10, y0 * 10))
                    ctx.line_to(*tx(x1 * 10, y1 * 10))
                ctx.stroke()
    buf = io.BytesIO()
    surf.write_to_png(buf)
    return buf.getvalue()
