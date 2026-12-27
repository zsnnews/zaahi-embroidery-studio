"""Calibration PES files for checking size on a physical Brother SE600.

Builds square artwork, runs it through the real pipeline (analysis -> engine ->
PES writer), then reads each PES back with the independent machine-view
reader. Usage:
    python tests/calibration.py OUTPUT_DIR   (set ZES_INKSTITCH_* to use Ink/Stitch)
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from PIL import Image, ImageDraw
from app.engine.ingest import rasterize, sniff_kind
from app.engine.analyze import analyze
from app.engine import digitize, export, machine_check
import io

out = sys.argv[1] if len(sys.argv) > 1 else "calibration"
os.makedirs(out, exist_ok=True)
cfg = {"engine": os.environ.get("ZES_ENGINE", "auto"), "inkstitch_cmd": os.environ.get("ZES_INKSTITCH_CMD", ""),
       "inkstitch_cwd": os.environ.get("ZES_INKSTITCH_CWD") or None,
       "inkstitch_env": {"PYTHONPATH": os.environ.get("ZES_INKSTITCH_PYTHONPATH", "")}}


def png(draw_fn):
    im = Image.new("RGB", (1000, 1000), "white")
    draw_fn(ImageDraw.Draw(im))
    b = io.BytesIO(); im.save(b, "PNG"); return b.getvalue()


def square(d):  # one solid square
    d.rectangle((100, 100, 899, 899), fill=(20, 40, 120))


def corners(d):  # four separate squares -> jumps between them
    for x, y in ((100, 100), (700, 100), (100, 700), (700, 700)):
        d.rectangle((x, y, x + 199, y + 199), fill=(160, 20, 30))


tests = [("TEST-A-20mm-square", square, 20), ("TEST-B-40mm-square", square, 40),
         ("TEST-C-44mm-square", square, 44), ("TEST-D-40mm-four-corners-jumps", corners, 40)]
report = []
for name, fn, mm in tests:
    data = png(fn)
    an = analyze(rasterize(data, sniff_kind(data, "t.png")), max_colors=1)
    for o in an["objects"]:
        pass
    edits = {o["id"]: {"kind": "fill"} for o in an["objects"]}
    r = digitize({"analysis": an, "design": {"width_mm": mm}, "edits": edits}, cfg)
    path = os.path.join(out, f"{name}.pes")
    open(path, "wb").write(r["pes"])
    mv = machine_check.read(r["pes"])
    sc = r["validation"]["size_check"]
    row = {"file": os.path.basename(path), "engine": r["engine"], "requested_mm": [sc["requested_width_mm"], sc["requested_height_mm"]],
           "machine_read_mm": [mv["width_mm"], mv["height_mm"]], "stored_header_mm": [mv["header_w_mm"], mv["header_h_mm"]],
           "x_range_mm": [mv["min_x_mm"], mv["max_x_mm"]], "y_range_mm": [mv["min_y_mm"], mv["max_y_mm"]],
           "center_mm": mv["center_mm"], "stitches": mv["stitches"], "jumps": mv["jumps"], "trim_codes": mv["trims"],
           "pes_block": {k: machine_check.read_pes_section(r["pes"])[k] for k in ("extents", "translate", "offset", "size", "center_mm")},
           "size_check": sc["status"], "valid": r["validation"]["valid"], "errors": r["validation"]["errors"]}
    report.append(row)
    print(json.dumps(row))
# Fallback diagnostic: the same 40 mm square written as a PEC-only PES (no PES
# design block). If the SE600 shows this one at 40 mm but not TEST-B, the
# machine is still misreading the PES design block.
import pyembroidery as pe, tempfile
pat = export.read_pes(open(os.path.join(out, "TEST-B-40mm-square.pes"), "rb").read())
with tempfile.TemporaryDirectory() as td:
    fp = os.path.join(td, "x.pes")
    pe.write_pes(pat, fp, {"truncated": True, "version": 6})
    data = open(fp, "rb").read()
open(os.path.join(out, "TEST-E-40mm-square-PEC-only.pes"), "wb").write(data)
mv = machine_check.read(data)
report.append({"file": "TEST-E-40mm-square-PEC-only.pes", "machine_read_mm": [mv["width_mm"], mv["height_mm"]],
               "note": "PEC-only fallback, no PES design block"})
print(json.dumps(report[-1]))
json.dump(report, open(os.path.join(out, "calibration-report.json"), "w"), indent=2)
