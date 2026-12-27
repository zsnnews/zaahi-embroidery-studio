"""End-to-end engine test: analyse sample art, digitize, validate, render."""
import os, sys, time, json
sys.path.insert(0, '.')
from app.engine.ingest import sniff_kind, rasterize
from app.engine.analyze import analyze
from app.engine import digitize, export

engine = sys.argv[1] if len(sys.argv) > 1 else 'native'
# For Ink/Stitch set ZES_INKSTITCH_CMD / ZES_INKSTITCH_CWD / ZES_INKSTITCH_PYTHONPATH as in the Dockerfile.
cfg = {"engine": engine, "inkstitch_cmd": os.environ.get("ZES_INKSTITCH_CMD", ""),
       "inkstitch_cwd": os.environ.get("ZES_INKSTITCH_CWD") or None,
       "inkstitch_env": {"PYTHONPATH": os.environ.get("ZES_INKSTITCH_PYTHONPATH", "")}}
for name, width in [('badge.png', 90), ('wordmark.jpg', 95), ('star.svg', 70)]:
    data = open(f'tests/samples/{name}', 'rb').read()
    t = time.time()
    img = rasterize(data, sniff_kind(data, name))
    an = analyze(img, max_colors=6)
    proj = {"analysis": an, "design": {"width_mm": width}, "edits": {}}
    print(f"\n== {name}: {len(an['colors'])} colors, {len(an['objects'])} objects, bg={an['background_mode']} ({time.time()-t:.1f}s)")
    for c in an['colors']: print('  color', c['source_hex'], '->', c['thread']['name'], c['thread']['catalog'])
    r = digitize(proj, cfg)
    for o in r['objects']: print('  ', o['id'], o['kind'], o['thread']['name'])
    s = r['stats']
    print(f"  engine={r['engine']} notes={r['notes']} stitches={s['stitch_count']} jumps={s['jump_count']} colors={len(s['threads'])} size={s['width_mm']}x{s['height_mm']}mm time={s['time_estimate_min']}min ({r['elapsed_s']}s)")
    print('  valid', r['validation']['valid'], r['validation']['errors'], r['validation']['warnings'])
    open(f'/tmp/{engine}_{name}.pes', 'wb').write(r['pes'])
    open(f'/tmp/{engine}_{name}.png', 'wb').write(export.render_png(r['_pattern']))
