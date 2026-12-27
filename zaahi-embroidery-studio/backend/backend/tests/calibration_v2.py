"""SE600 calibration set v2 (top-left stitch origin fix).

Builds 5 test designs through the real pipeline, then for each one:
artwork -> studio preview (pyembroidery read-back) -> independent render of the
PES bytes (own PEC decoder, no pyembroidery). Writes PES files, a JSON report
and a comparison sheet PNG.
Usage: python tests/calibration_v2.py OUT_DIR
"""
import io, json, os, sys, math
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from PIL import Image, ImageDraw, ImageFont
from app.engine.ingest import rasterize, sniff_kind
from app.engine.analyze import analyze
from app.engine import digitize, export, machine_check

out = sys.argv[1]; os.makedirs(out, exist_ok=True)
cfg = {"engine": os.environ.get("ZES_ENGINE", "auto"), "inkstitch_cmd": os.environ.get("ZES_INKSTITCH_CMD", ""),
       "inkstitch_cwd": os.environ.get("ZES_INKSTITCH_CWD") or None,
       "inkstitch_env": {"PYTHONPATH": os.environ.get("ZES_INKSTITCH_PYTHONPATH", "")}}
C = (25, 60, 150)
tests = [
    ("TEST-1-20mm-square", 20, lambda d: d.rectangle((100, 100, 899, 899), fill=C)),
    ("TEST-2-20mm-circle", 20, lambda d: d.ellipse((100, 100, 899, 899), fill=(160, 25, 35))),
    ("TEST-3-20mm-triangle", 20, lambda d: d.polygon([(500, 100), (899, 899), (100, 899)], fill=(30, 130, 50))),
    ("TEST-4-20mm-plus", 20, lambda d: (d.rectangle((380, 100, 619, 899), fill=(120, 30, 140)), d.rectangle((100, 380, 899, 619), fill=(120, 30, 140)))),
    ("TEST-5-40mm-square", 40, lambda d: d.rectangle((100, 100, 899, 899), fill=C)),
]
CELL = 260
def panel(title):
    im = Image.new("RGB", (CELL, CELL + 22), "white"); d = ImageDraw.Draw(im)
    d.text((6, CELL + 5), title, fill=(60, 60, 60)); return im, d
def draw_runs(runs, size_mm, color, title, field=None):
    im, d = panel(title)
    s = (CELL - 20) / max(size_mm)
    for run in runs:
        pts = [(10 + x * s, 10 + y * s) for x, y in run]
        if len(pts) > 1: d.line(pts, fill=color, width=1)
    d.rectangle((10, 10, 10 + size_mm[0] * s, 10 + size_mm[1] * s), outline=(220, 60, 60))
    return im
report, rows = [], []
for name, mm, fn in tests:
    art = Image.new("RGB", (1000, 1000), "white"); fn(ImageDraw.Draw(art))
    b = io.BytesIO(); art.save(b, "PNG"); data = b.getvalue()
    an = analyze(rasterize(data, sniff_kind(data, "t.png")), max_colors=1)
    r = digitize({"analysis": an, "design": {"width_mm": mm}, "edits": {o["id"]: {"kind": "fill"} for o in an["objects"]}}, cfg)
    pes = r["pes"]; open(os.path.join(out, name + ".pes"), "wb").write(pes)
    mv = machine_check.read(pes, with_points=True)
    # A: artwork
    a = art.resize((CELL, CELL)); A = Image.new("RGB", (CELL, CELL + 22), "white"); A.paste(a, (0, 0))
    ImageDraw.Draw(A).text((6, CELL + 5), "A. artwork", fill=(60, 60, 60))
    # B: studio preview (stitches read back by pyembroidery, centered)
    pr = [[(run[i] - min(r2[0::2] for r2 in [run])[0] if False else run[i], run[i + 1]) for i in range(0, len(run), 2)] for b_ in r["preview"] for run in b_["runs"]]
    allx = [p[0] for rr in pr for p in rr]; ally = [p[1] for rr in pr for p in rr]
    pr = [[(x - min(allx), y - min(ally)) for x, y in rr] for rr in pr]
    B = draw_runs(pr, (max(allx) - min(allx), max(ally) - min(ally)), (40, 40, 160), "B. studio preview")
    # C: independent parse of the PES bytes
    Cp = draw_runs(mv["runs"], (mv["width_mm"], mv["height_mm"]), (20, 120, 60),
                   f"C. parsed PES {mv['width_mm']:.1f}x{mv['height_mm']:.1f}")
    row = Image.new("RGB", (CELL * 3 + 40, CELL + 22), "white")
    for k, im in enumerate((A, B, Cp)): row.paste(im, (k * (CELL + 20), 0))
    rows.append((name, row))
    sc = r["validation"]["size_check"]
    rep = {"file": name + ".pes", "requested_mm": [sc["requested_width_mm"], sc["requested_height_mm"]],
           "parsed_pes_mm": [mv["width_mm"], mv["height_mm"]],
           "stream_x_range_mm": [mv["min_x_mm"], mv["max_x_mm"]], "stream_y_range_mm": [mv["min_y_mm"], mv["max_y_mm"]],
           "stitches": mv["stitches"], "jumps": mv["jumps"] + mv["trims"], "color_changes": mv["color_changes"],
           "ends_with_END": mv["ended"], "valid": r["validation"]["valid"], "errors": r["validation"]["errors"]}
    report.append(rep); print(json.dumps(rep))
sheet = Image.new("RGB", (CELL * 3 + 40 + 220, len(rows) * (CELL + 40)), "white"); d = ImageDraw.Draw(sheet)
for i, (name, row) in enumerate(rows):
    sheet.paste(row, (220, i * (CELL + 40) + 10)); d.text((10, i * (CELL + 40) + 120), name, fill=(0, 0, 0))
sheet.save(os.path.join(out, "comparison-sheet.png"))
json.dump(report, open(os.path.join(out, "calibration-v2-report.json"), "w"), indent=2)
