# Zaahi Embroidery Studio API (v1)

Base URL: your backend address, e.g. `https://zaahi-embroidery-api.onrender.com`. Interactive docs are at `/api/docs`.

**Authentication.** `POST /api/v1/projects` returns a `token`. Send it on every project call as
`Authorization: Bearer <token>`. A wrong or missing token returns 401/404. Optional tier access is sent as `X-ZES-Access: <access_token>` (from `/api/v1/access`).

**Units.** Millimetres for all geometry. Thread colors are `#rrggbb` from the Brother palette in `/config`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/health` | Status, engine, whether Ink/Stitch is installed |
| GET | `/api/v1/config` | Machine profile (SE600), Brother thread palette, stitch defaults, tier features, limits |
| POST | `/api/v1/access` | `{code}` → `{access_token, tier}` |
| POST | `/api/v1/projects` | **Artwork upload + analysis + object separation.** multipart: `file` (PNG/JPG/SVG/PDF), `max_colors`, `detail` (`simple`/`standard`/`fine`), `bg_tolerance`. Returns `token` + project state |
| GET | `/api/v1/projects/{id}` | Project state (analysis, objects, order, design size, last result) |
| GET | `/api/v1/projects/{id}/artwork/original` · `/separation` | Rasterized artwork, color separation PNG |
| POST | `/api/v1/projects/{id}/analyze` | **Re-analyze** with `{max_colors, detail, bg_tolerance}` (resets edits) |
| PATCH | `/api/v1/projects/{id}/design` | `{width_mm}` or `{height_mm}` (proportional) |
| PATCH | `/api/v1/projects/{id}/objects/{oid}` | **Stitch editing:** `{kind, settings, thread_hex, enabled, name}` |
| PUT | `/api/v1/projects/{id}/order` | `{order: [object ids]}` sewing sequence |
| PATCH | `/api/v1/projects/{id}/colors/{index}` | `{thread_hex}` recolor every object of one artwork color |
| POST | `/api/v1/projects/{id}/digitize` | **Stitch generation** → writes PES, validates it, returns stats, checks and exact stitch preview |
| GET | `/api/v1/projects/{id}/export/pes` | **PES export** (only if the latest digitize is valid and current) |
| GET | `/api/v1/projects/{id}/export/spec-sheet.pdf` | Production specification sheet |
| GET | `/api/v1/projects/{id}/export/render.png` | Thread-style render of the real stitch data |
| POST | `/api/v1/projects/{id}/save` | **Project saving** (keeps it for the saved retention period) |
| DELETE | `/api/v1/projects/{id}` | Delete project and files now |

### Stitch types (`kind`) and settings

| kind | settings (defaults) |
|---|---|
| `auto` | Picks fill, satin or running from the shape's width at the chosen size |
| `fill` (tatami) | `angle` 45, `density_mm` 0.40, `stitch_length_mm` 3.0, `underlay` `edge+tatami`, `pull_comp_mm` 0.2 |
| `satin` | `density_mm` 0.40, `underlay` `auto`, `pull_comp_mm` 0.2 |
| `running` | `stitch_length_mm` 2.5, `repeats` 1 (3 = bean/triple) |
| `zigzag` | `density_mm` 1.2, `width_mm` 2.0 |
| `applique` | `border_width_mm` 3.0, `density_mm` 0.45, `tackdown_inset_mm` 0.6. Sews placement → stop → tack-down → stop → satin cover |

### Digitize response (abridged)

```json
{
  "engine": "inkstitch",
  "validation": {"valid": true, "errors": [], "warnings": [], "checks": [{"label": "Fits the 4 x 4 in (100 x 100 mm) field", "ok": true, "detail": "80.4 x 80.4 mm"}]},
  "stats": {"stitch_count": 8916, "width_mm": 80.4, "height_mm": 80.4, "color_changes": 2, "jump_count": 17,
            "time_estimate_min": 17.1, "threads": [{"step": 1, "hex": "#0e1f7c", "name": "Prussian Blue", "catalog": "1", "stitches": 6506}]},
  "preview": [{"hex": "#0e1f7c", "runs": [[x1, y1, x2, y2, "..."]]}],
  "objects": [{"id": "obj1", "kind": "fill", "auto": false, "settings": {}, "thread": {}}]
}
```

`preview` holds the exact needle positions read back from the written PES, grouped by color and split at jumps.

### PES validation (Brother SE600 profile)

The written bytes are read back with pyembroidery. The checks:
- `#PES` header present
- PEC block (`LA:`) present at the offset in the header
- the file re-reads successfully
- it contains stitches
- size ≤ 100 × 100 mm
- every coordinate is inside the hoop
- longest stitch ≤ 12.1 mm
- thread count matches the color changes
- the file ends with END
- warnings for very short stitches and high density

Any failed error check blocks the download.

### Errors
`400` bad input · `401/404` missing or wrong token · `403` feature needs a higher tier · `409` export before a valid, current digitize · `413` file too large · `415` unsupported or unsafe file · `422` no stitchable shapes · `429` rate limit (see `Retry-After`) · `503` engine busy.
