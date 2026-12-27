"""Zaahi Embroidery Studio API.

Run:  uvicorn app.main:app --host 0.0.0.0 --port 8000
Docs: /api/docs (interactive) - see docs/API.md for the reference.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import time

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from . import specsheet, storage
from .config import TIERS, settings
from .engine import digitize as run_digitize, export, inkstitch_engine
from .engine.analyze import analyze
from .engine.ingest import ArtworkError, rasterize, sniff_kind
from .engine.plan import DEFAULTS, KINDS, auto_kind, build_plan, clamp_settings, design_transform
from .engine.threads import public_palette, thread_by_hex
from .security import (check_project_token, issue_tier_token, job_slot, limiter, new_project_token,
                       tier_from_request)

app = FastAPI(title="Zaahi Embroidery Studio API", version=settings.VERSION,
              docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")
app.add_middleware(CORSMiddleware, allow_origins=settings.ALLOWED_ORIGINS, allow_credentials=False,
                   allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
                   allow_headers=["Authorization", "Content-Type", "X-ZES-Access"],
                   expose_headers=["Content-Disposition", "Retry-After"], max_age=600)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    cl = request.headers.get("content-length")
    if cl and cl.isdigit() and int(cl) > (settings.MAX_UPLOAD_MB + 1) * 1024 * 1024:
        return JSONResponse({"detail": f"Upload is larger than {settings.MAX_UPLOAD_MB:g} MB."}, status_code=413)
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["X-Frame-Options"] = "DENY"
    return resp


@app.on_event("startup")
def _startup():
    os.makedirs(settings.DATA_DIR, exist_ok=True)
    storage.start_cleanup_thread()


def engine_cfg() -> dict:
    return {"engine": settings.ENGINE, "inkstitch_cmd": settings.INKSTITCH_CMD,
            "inkstitch_timeout": settings.INKSTITCH_TIMEOUT,
            "inkstitch_cwd": os.environ.get("ZES_INKSTITCH_CWD") or None,
            "inkstitch_env": {"PYTHONPATH": os.environ["ZES_INKSTITCH_PYTHONPATH"]} if os.environ.get("ZES_INKSTITCH_PYTHONPATH") else {}}


# ---------- helpers ----------

def _authed(request: Request, pid: str) -> dict:
    st = storage.load(pid)
    check_project_token(request, st["token_hash"])
    return st


def _inputs_digest(st: dict) -> str:
    keep = {"design": st.get("design"), "edits": st.get("edits"), "order": st.get("order"),
            "colors": [(c["index"], (c.get("thread_override") or c["thread"])["hex"]) for c in st["analysis"]["colors"]],
            "analysis_rev": st.get("analysis_rev")}
    return hashlib.sha256(json.dumps(keep, sort_keys=True).encode()).hexdigest()


def _public_objects(st: dict) -> list:
    scale, *_ = design_transform(st)
    # Same stitch-type decisions the engine will make (incl. the satin-fit check).
    planned = {p["id"]: p["kind"] for p in build_plan(st)["objects"]}
    out = []
    for o in st["analysis"]["objects"]:
        e = st.get("edits", {}).get(o["id"], {})
        kind = e.get("kind") or "auto"
        resolved = planned.get(o["id"]) or (auto_kind(o, scale) if kind == "auto" else kind)
        s = dict(DEFAULTS[resolved])
        s.update({k: v for k, v in clamp_settings(e.get("settings", {})).items() if k in s})
        thread = thread_by_hex(e["thread_hex"]) if e.get("thread_hex") else next(
            (c.get("thread_override") or c["thread"] for c in st["analysis"]["colors"] if c["index"] == o["color_index"]), None)
        out.append({"id": o["id"], "name": e.get("name") or o["name"], "color_index": o["color_index"],
                    "kind": kind, "resolved_kind": resolved, "settings": s, "enabled": e.get("enabled", True),
                    "thread": thread, "bbox": o["bbox"], "polygons": o["polygons"],
                    "width_mm": round(o["metrics"]["width_median_px"] * scale, 2),
                    "area_mm2": round(o["metrics"]["area_px"] * scale * scale, 1)})
    return out


def _state_view(pid: str, st: dict) -> dict:
    scale, _, _, wmm, hmm = design_transform(st)
    order = st.get("order") or [o["id"] for o in st["analysis"]["objects"]]
    res = None
    rp = storage.path(pid, "result.json")
    if os.path.exists(rp):
        with open(rp, encoding="utf-8") as f:
            res = json.load(f)
        res["stale"] = res.get("digest") != _inputs_digest(st)
    return {
        "project_id": pid, "filename": st.get("filename"), "tier": st.get("tier", "customer"),
        "saved": st.get("saved", False), "created": st.get("created"), "updated": st.get("updated"),
        "analysis": {"image_size": st["analysis"]["image_size"], "art_bbox": st["analysis"]["art_bbox"],
                     "background_mode": st["analysis"]["background_mode"], "colors": st["analysis"]["colors"],
                     "options": st.get("analysis_options", {})},
        "design": {"width_mm": round(wmm, 2), "height_mm": round(hmm, 2), "scale_mm_per_px": scale,
                   "aspect": (st["analysis"]["art_bbox"][2] - st["analysis"]["art_bbox"][0]) /
                             max(1e-6, st["analysis"]["art_bbox"][3] - st["analysis"]["art_bbox"][1])},
        "objects": _public_objects(st), "order": order, "result": res,
    }


def _run_analysis(st: dict, pid: str, img_png: bytes, max_colors: int, detail: str, bg_tolerance: float) -> None:
    from PIL import Image
    img = Image.open(io.BytesIO(img_png))
    an = analyze(img, max_colors=max_colors, bg_tolerance=bg_tolerance, detail=detail)
    if not an["objects"]:
        raise HTTPException(422, "No stitchable shapes were found. Try a higher-contrast image or a different background setting.")
    storage.write_bytes(pid, "separation.png", an.pop("separation_png"))
    st["analysis"] = an
    st["analysis_options"] = {"max_colors": max_colors, "detail": detail, "bg_tolerance": bg_tolerance}
    st["analysis_rev"] = st.get("analysis_rev", 0) + 1
    st["edits"], st["order"] = {}, [o["id"] for o in an["objects"]]
    bx = an["art_bbox"]
    w, h = bx[2] - bx[0], bx[3] - bx[1]
    # Default size: as large as fits the 4 x 4 in field with a margin that
    # leaves room for pull compensation and satin ends, which add ~1-2 mm.
    st["design"] = {"width_mm": round(min(92.0, 92.0 * w / max(h, 1e-6)), 1)}
    for f in ("design.pes", "result.json"):
        try:
            os.remove(storage.path(pid, f))
        except FileNotFoundError:
            pass


# ---------- public endpoints ----------

@app.get("/api/v1/health")
def health():
    return {"ok": True, "version": settings.VERSION,
            "engine": settings.ENGINE,
            "inkstitch_available": inkstitch_engine.available(settings.INKSTITCH_CMD)}


@app.get("/api/v1/config")
def config(request: Request):
    tier = tier_from_request(request)
    return {"machine": export.SE600, "palette": public_palette(), "kinds": KINDS, "defaults": DEFAULTS,
            "tier": tier, "tier_features": TIERS[tier], "max_upload_mb": settings.MAX_UPLOAD_MB,
            "accepted": ["png", "jpg", "jpeg", "svg", "pdf"],
            "retention_hours": settings.RETENTION_HOURS, "saved_retention_days": settings.SAVED_RETENTION_DAYS}


class AccessIn(BaseModel):
    code: str = Field(min_length=3, max_length=128)


@app.post("/api/v1/access")
def access(body: AccessIn, request: Request):
    limiter.hit(request, "access", 10)
    tok = issue_tier_token(body.code)
    if not tok:
        raise HTTPException(403, "That access code is not valid.")
    return {"access_token": tok, "tier": tier_from_request_token(tok)}


def tier_from_request_token(tok: str) -> str:
    import base64
    return base64.urlsafe_b64decode(tok.encode()).decode().split(".")[0]


@app.post("/api/v1/projects", status_code=201)
async def create_project(request: Request, file: UploadFile = File(...), max_colors: int = Form(6),
                         detail: str = Form("standard"), bg_tolerance: float = Form(12.0)):
    tier = tier_from_request(request)
    limiter.hit(request, "upload", settings.RATE_UPLOADS, tier)
    limit = int(settings.MAX_UPLOAD_MB * 1024 * 1024)
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"Upload is larger than {settings.MAX_UPLOAD_MB:g} MB.")
    if not data:
        raise HTTPException(400, "The file is empty.")
    name = os.path.basename(file.filename or "artwork")[:120]
    max_colors = max(1, min(TIERS[tier]["max_colors"], int(max_colors)))
    detail = detail if detail in ("simple", "standard", "fine") else "standard"
    bg_tolerance = max(4.0, min(40.0, float(bg_tolerance)))
    return await run_in_threadpool(_create_sync, data, name, tier, max_colors, detail, bg_tolerance)


def _create_sync(data, name, tier, max_colors, detail, bg_tolerance):
    try:
        kind = sniff_kind(data, name)
        img = rasterize(data, kind)
    except ArtworkError as e:
        raise HTTPException(415, str(e))
    pid = storage.new_id()
    token, token_hash = new_project_token()
    buf = io.BytesIO()
    img.save(buf, "PNG")
    st = {"token_hash": token_hash, "filename": name, "source_kind": kind, "tier": tier,
          "created": time.time(), "saved": False}
    storage.create(pid, st)
    try:
        storage.write_bytes(pid, "art.png", buf.getvalue())
        with job_slot():
            _run_analysis(st, pid, buf.getvalue(), max_colors, detail, bg_tolerance)
        storage.save(pid, st)
    except Exception:
        storage.delete(pid)
        raise
    return {"token": token, **_state_view(pid, st)}


@app.get("/api/v1/projects/{pid}")
def get_project(pid: str, request: Request):
    return _state_view(pid, _authed(request, pid))


@app.get("/api/v1/projects/{pid}/artwork/{which}")
def get_artwork(pid: str, which: str, request: Request):
    _authed(request, pid)
    name = {"original": "art.png", "separation": "separation.png"}.get(which)
    if not name:
        raise HTTPException(404, "Unknown image.")
    return Response(storage.read_bytes(pid, name), media_type="image/png")


class AnalyzeIn(BaseModel):
    max_colors: int = 6
    detail: str = "standard"
    bg_tolerance: float = 12.0


@app.post("/api/v1/projects/{pid}/analyze")
def reanalyze(pid: str, body: AnalyzeIn, request: Request):
    """Re-run artwork analysis and object separation (resets object edits)."""
    with storage.lock_for(pid):
        st = _authed(request, pid)
        tier = st.get("tier", "customer")
        limiter.hit(request, "digitize", settings.RATE_DIGITIZE, tier)
        mc = max(1, min(TIERS[tier]["max_colors"], body.max_colors))
        detail = body.detail if body.detail in ("simple", "standard", "fine") else "standard"
        with job_slot():
            _run_analysis(st, pid, storage.read_bytes(pid, "art.png"), mc, detail, max(4.0, min(40.0, body.bg_tolerance)))
        storage.save(pid, st)
        return _state_view(pid, st)


class DesignIn(BaseModel):
    width_mm: float | None = None
    height_mm: float | None = None


@app.patch("/api/v1/projects/{pid}/design")
def set_design(pid: str, body: DesignIn, request: Request):
    with storage.lock_for(pid):
        st = _authed(request, pid)
        if body.width_mm:
            st["design"] = {"width_mm": max(5.0, min(400.0, body.width_mm))}
        elif body.height_mm:
            st["design"] = {"height_mm": max(5.0, min(400.0, body.height_mm))}
        storage.save(pid, st)
        return _state_view(pid, st)


class ObjectEdit(BaseModel):
    kind: str | None = None
    settings: dict | None = None
    thread_hex: str | None = None
    enabled: bool | None = None
    name: str | None = None


@app.patch("/api/v1/projects/{pid}/objects/{oid}")
def edit_object(pid: str, oid: str, body: ObjectEdit, request: Request):
    """Stitch editing for one object: stitch type, settings, thread, on/off, name."""
    with storage.lock_for(pid):
        st = _authed(request, pid)
        if oid not in {o["id"] for o in st["analysis"]["objects"]}:
            raise HTTPException(404, "Object not found.")
        tier = TIERS[st.get("tier", "customer")]
        e = st.setdefault("edits", {}).setdefault(oid, {})
        if body.kind is not None:
            if body.kind not in ("auto",) + KINDS:
                raise HTTPException(400, "Unknown stitch type.")
            if body.kind == "applique" and not tier["applique"]:
                raise HTTPException(403, "Applique is available on Personal and Professional access.")
            e["kind"] = body.kind
        if body.settings is not None:
            s = clamp_settings(body.settings)
            if not tier["advanced"]:
                s = {k: v for k, v in s.items() if k not in ("pull_comp_mm", "underlay", "tackdown_inset_mm")}
            e.setdefault("settings", {}).update(s)
        if body.thread_hex is not None:
            if body.thread_hex == "":
                e.pop("thread_hex", None)
            elif not (len(body.thread_hex) == 7 and body.thread_hex.startswith("#")):
                raise HTTPException(400, "thread_hex must look like #rrggbb.")
            else:
                e["thread_hex"] = thread_by_hex(body.thread_hex)["hex"]
        if body.enabled is not None:
            e["enabled"] = body.enabled
        if body.name is not None:
            e["name"] = body.name.strip()[:60]
        storage.save(pid, st)
        return _state_view(pid, st)


class OrderIn(BaseModel):
    order: list[str]


@app.put("/api/v1/projects/{pid}/order")
def set_order(pid: str, body: OrderIn, request: Request):
    with storage.lock_for(pid):
        st = _authed(request, pid)
        ids = [o["id"] for o in st["analysis"]["objects"]]
        if sorted(body.order) != sorted(ids):
            raise HTTPException(400, "order must list every object id exactly once.")
        st["order"] = body.order
        storage.save(pid, st)
        return _state_view(pid, st)


class ColorIn(BaseModel):
    thread_hex: str


@app.patch("/api/v1/projects/{pid}/colors/{index}")
def set_color(pid: str, index: int, body: ColorIn, request: Request):
    """Change the thread for every object of one artwork color."""
    with storage.lock_for(pid):
        st = _authed(request, pid)
        for c in st["analysis"]["colors"]:
            if c["index"] == index:
                c["thread_override"] = thread_by_hex(body.thread_hex)
                break
        else:
            raise HTTPException(404, "Color not found.")
        storage.save(pid, st)
        return _state_view(pid, st)


@app.post("/api/v1/projects/{pid}/digitize")
def digitize_project(pid: str, request: Request):
    """Generate stitches with the embroidery engine, write and validate the PES."""
    with storage.lock_for(pid):
        st = _authed(request, pid)
        limiter.hit(request, "digitize", settings.RATE_DIGITIZE, st.get("tier", "customer"))
        with job_slot():
            try:
                r = run_digitize(st, engine_cfg())
            except ValueError as e:
                raise HTTPException(422, str(e))
            except Exception as e:
                raise HTTPException(500, f"Digitizing failed: {str(e)[:200]}")
        pat = r.pop("_pattern")
        pes = r.pop("pes")
        r["digest"] = _inputs_digest(st)
        r["created"] = time.time()
        if r["validation"]["valid"]:
            storage.write_bytes(pid, "design.pes", pes)
            storage.write_bytes(pid, "render.png", export.render_png(pat))
        else:
            for f in ("design.pes", "render.png"):
                try:
                    os.remove(storage.path(pid, f))
                except FileNotFoundError:
                    pass
        with open(storage.path(pid, "result.json"), "w", encoding="utf-8") as f:
            json.dump(r, f)
        storage.save(pid, st)
        r["stale"] = False
        return r


def _require_valid(pid: str, st: dict) -> dict:
    rp = storage.path(pid, "result.json")
    if not os.path.exists(rp):
        raise HTTPException(409, "Digitize the design first.")
    with open(rp, encoding="utf-8") as f:
        r = json.load(f)
    if r.get("digest") != _inputs_digest(st):
        raise HTTPException(409, "The design changed since it was digitized. Digitize again before exporting.")
    if not r["validation"]["valid"]:
        raise HTTPException(409, "The design did not pass Brother SE600 validation: " + "; ".join(r["validation"]["errors"]))
    return r


def _download_name(st: dict, ext: str) -> str:
    base = os.path.splitext(st.get("filename") or "design")[0]
    safe = "".join(ch if ch.isalnum() or ch in "-_ " else "_" for ch in base).strip() or "design"
    return f"{safe[:60]}-SE600.{ext}"


@app.get("/api/v1/projects/{pid}/export/pes")
def export_pes(pid: str, request: Request):
    st = _authed(request, pid)
    limiter.hit(request, "export", settings.RATE_EXPORT, st.get("tier", "customer"))
    _require_valid(pid, st)
    data = storage.read_bytes(pid, "design.pes")
    # Re-validate the exact bytes being served.
    if not export.validate_pes(data)["valid"]:
        raise HTTPException(500, "Stored PES failed re-validation.")
    return Response(data, media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{_download_name(st, "pes")}"'})


@app.get("/api/v1/projects/{pid}/export/render.png")
def export_render(pid: str, request: Request):
    st = _authed(request, pid)
    _require_valid(pid, st)
    return Response(storage.read_bytes(pid, "render.png"), media_type="image/png",
                    headers={"Content-Disposition": f'attachment; filename="{_download_name(st, "png")}"'})


@app.get("/api/v1/projects/{pid}/export/spec-sheet.pdf")
def export_spec(pid: str, request: Request):
    st = _authed(request, pid)
    limiter.hit(request, "export", settings.RATE_EXPORT, st.get("tier", "customer"))
    r = _require_valid(pid, st)
    pdf = specsheet.build(st, r, storage.read_bytes(pid, "render.png"))
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{_download_name(st, "pdf").replace("-SE600.pdf", "-spec-sheet.pdf")}"'})


@app.post("/api/v1/projects/{pid}/save")
def save_project(pid: str, request: Request):
    with storage.lock_for(pid):
        st = _authed(request, pid)
        st["saved"] = True
        storage.save(pid, st)
        return {"saved": True, "kept_days": settings.SAVED_RETENTION_DAYS}


@app.delete("/api/v1/projects/{pid}", status_code=204)
def delete_project(pid: str, request: Request):
    _authed(request, pid)
    storage.delete(pid)
    return Response(status_code=204)
