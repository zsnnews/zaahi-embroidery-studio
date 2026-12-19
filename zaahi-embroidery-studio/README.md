# Zaahi Embroidery Studio

A browser-based embroidery digitizing studio for zaahistudios.com. A visitor uploads a logo, the server separates it into thread colors and shapes, real stitches are generated, and the visitor can edit stitch types, settings, threads and sewing order. They can preview the result on fabric and garments, then download a PES file validated for the Brother SE600 (4 × 4 in), plus a production spec sheet.

**Install:** see [INSTALL.md](INSTALL.md). **API:** see [docs/API.md](docs/API.md).

## Folder map

```
frontend/   index.html · styles.css · app.js     → upload to public_html/embroidery-studio/
muse/       muse-embed-iframe.html · muse-embed-direct.html   → paste into Muse Insert HTML
backend/    FastAPI service, Dockerfile, render.yaml           → deploy to Render
  app/main.py              API endpoints
  app/security.py          project tokens, access tiers, rate limits
  app/storage.py           project files + retention cleanup
  app/specsheet.py         PDF production sheet
  app/engine/ingest.py     PNG/JPG/SVG/PDF validation and rasterizing
  app/engine/analyze.py    color separation, background removal, objects, skeletons
  app/engine/plan.py       sizing, auto stitch-type choice, settings
  app/engine/inkstitch_engine.py  Ink/Stitch adapter (SVG + inkstitch:* params → CLI)
  app/engine/native.py     built-in stitch engine (fallback)
  app/engine/export.py     PES writing, SE600 validation, stats, previews
  inkstitch/               headless shim + pinned Ink/Stitch dependencies
  tests/                   API tests and sample artwork
```

## How the pieces fit

1. **Analysis (own code, OpenCV + scikit-image).** Removes the transparent background, or the solid background around the edge. Clusters colors in Lab space, cleans anti-aliasing, splits each color into connected shapes (with holes), and computes each shape's skeleton and stroke width. This is computer vision, not a generative AI model.
2. **Stitch generation (Ink/Stitch v3.3.0).** Each object becomes an SVG path with Ink/Stitch parameters:
   - fills use `tatami_fill` with underlay, angle, spacing and expand;
   - narrow shapes become satin columns along their centerline;
   - thin lines become running or bean stitch;
   - applique is placement + tack-down + satin cover, with stops between.

   Ink/Stitch's documented command line (`--extension=zip --format-pes=True`) produces the stitches. If Ink/Stitch is unavailable or fails on a design, a native engine (shapely + pyembroidery) generates the same stitch types, and the result says which engine was used.
3. **File processing (pyembroidery 1.5.1).** Assigns the chosen Brother threads, centers the design, writes PES v6 (splitting stitches over 12.1 mm), reads the bytes back and validates them against the SE600 profile.
4. **Preview.** The *Stitch data* view draws the exact needle points from the PES. The *Simulation* view draws thread texture on fabric and garments and is labelled as an approximation.

## What was verified (Dec 19, 2026)

- Ink/Stitch v3.3.0 runs headless with the included shim. Fill, satin, zigzag, running and applique exports were tested.
- The automated API tests pass with both engines. They cover:
  - bad and unsafe uploads;
  - token access control;
  - the oversize error;
  - export blocked until a valid, current digitize;
  - Professional access and applique stops;
  - JPG and PDF uploads.
- Both requirement files were installed into clean environments and the tests were rerun there.
- The UI was exercised in headless Chrome at desktop and phone sizes:
  - upload, then auto-digitize;
  - object edit, regenerate;
  - fabric and garment simulation;
  - PES, preview and spec sheet downloads;
  - Professional access, applique.
- **Not yet verified:**
  - the Docker image build (no Docker daemon was available; its steps were reproduced manually);
  - a live Render deployment;
  - sewing a file on a physical SE600. Test-sew before production.

## Known limits (next phase candidates)

- Editing works on whole objects (stitch type, angle, density, length, underlay, pull compensation, thread, order, on/off). Node-level path editing, splitting or merging shapes, and hand-placed satin rails, like StitchArtist Level 2, are not built yet.
- SVG and PDF are rasterized at ~0.1 mm resolution before analysis rather than reading their vector paths directly.
- Photos and gradients reduce to flat thread colors. Clean logos give the best results.
- Rate limits are kept in memory, so run one backend instance (the default).
- Access tiers use access codes, not user accounts or payments.

## License note

Ink/Stitch is GPL-3.0 and is run unmodified as a separate program on the server. `backend/inkstitch/sitecustomize.py` only lets its command line start without the desktop GUI library.
