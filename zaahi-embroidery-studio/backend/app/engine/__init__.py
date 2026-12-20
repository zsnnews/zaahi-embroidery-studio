"""Zaahi Embroidery Studio digitizing pipeline."""
from __future__ import annotations

import time

from . import export, inkstitch_engine, native
from .plan import build_plan


def digitize(project: dict, cfg: dict) -> dict:
    """Generate stitches, write a PES, validate it and collect stats.

    Returns a dict with: pes (bytes), validation, stats, preview, engine, plan_summary.
    """
    t0 = time.time()
    plan = build_plan(project)
    if not plan["objects"]:
        raise ValueError("No objects are enabled for stitching.")
    w, h = plan["width_mm"], plan["height_mm"]
    fw, fh = export.SE600["field_mm"]
    size_error = None
    if w > fw + 0.05 or h > fh + 0.05:
        size_error = (f"Design is {w:.1f} x {h:.1f} mm; the Brother SE600 field is "
                      f"{fw:.0f} x {fh:.0f} mm (4 x 4 in). Reduce the size.")

    engine_used, notes = "native", []
    want = cfg.get("engine", "auto")
    if want in ("auto", "inkstitch") and inkstitch_engine.available(cfg.get("inkstitch_cmd")):
        try:
            pat, blocks = inkstitch_engine.build_pattern(plan, cfg)
            engine_used = "inkstitch"
        except Exception as e:  # fall back but say so
            if want == "inkstitch":
                raise
            notes.append(f"Ink/Stitch could not process this design, native engine used instead ({str(e)[:160]}).")
            pat, blocks = native.build_pattern(plan, cfg)
    else:
        if want == "inkstitch":
            raise RuntimeError("Ink/Stitch is not installed on the server.")
        pat, blocks = native.build_pattern(plan, cfg)

    export.center_pattern(pat)

    # Size lock: the requested size is the size the stitches must have. Pull
    # compensation and satin ends add a little, so measure the real stitches
    # and regenerate at a corrected scale (at most twice).
    design = project.get("design", {}) or {}
    controlling = "height" if design.get("height_mm") and not design.get("width_mm") else "width"
    requested = {"width_mm": w, "height_mm": h, "controlling": controlling}
    for _ in range(2):
        b = pat.bounds()
        actual = ((b[2] - b[0]) / 10.0) if controlling == "width" else ((b[3] - b[1]) / 10.0)
        target = requested[f"{controlling}_mm"]
        if actual <= 0 or abs(actual - target) <= 0.25 or size_error:
            break
        adj = dict(project)
        adj["design"] = {f"{controlling}_mm": (design.get(f"{controlling}_mm") or target) * target / actual}
        design = adj["design"]
        plan = build_plan(adj)
        if engine_used == "inkstitch":
            pat, blocks = inkstitch_engine.build_pattern(plan, cfg)
        else:
            pat, blocks = native.build_pattern(plan, cfg)
        export.center_pattern(pat)

    pes = export.write_pes(pat)
    validation = export.validate_pes(pes, requested=requested)
    final = validation.pop("pattern", None) or pat
    export.center_pattern(final)  # file is top-left based; previews/renders are centered
    if size_error and size_error not in validation["errors"]:
        validation["errors"].insert(0, size_error)
        validation["valid"] = False
    st = export.stats(final, blocks)
    return {
        "pes": pes,
        "validation": validation,
        "stats": st,
        "preview": export.preview_data(final),
        "engine": engine_used,
        "notes": notes,
        "objects": [{"id": o["id"], "name": o["name"], "kind": o["kind"], "auto": o["auto"],
                     "settings": o["settings"], "thread": o["thread"]} for o in plan["objects"]],
        "requested": {k: (round(v, 2) if isinstance(v, float) else v) for k, v in requested.items()},
        "elapsed_s": round(time.time() - t0, 2),
        "_pattern": final,
    }
