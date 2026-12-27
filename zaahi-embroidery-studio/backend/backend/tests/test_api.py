"""API tests: run with  ZES_DATA_DIR=/tmp/zes-test python -m pytest -q tests/test_api.py"""
import os, sys
os.environ.setdefault("ZES_DATA_DIR", "/tmp/zes-test")
os.environ.setdefault("ZES_ACCESS_CODES", "professional:pro-test-code")
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from fastapi.testclient import TestClient
from app.main import app
import pyembroidery, io, tempfile

c = TestClient(app)
S = os.path.join(os.path.dirname(__file__), "samples")


def upload(name, headers=None):
    with open(os.path.join(S, name), "rb") as f:
        r = c.post("/api/v1/projects", files={"file": (name, f.read())}, data={"max_colors": 6}, headers=headers or {})
    assert r.status_code == 201, r.text
    return r.json()


def test_health_config():
    assert c.get("/api/v1/health").json()["ok"]
    cfg = c.get("/api/v1/config").json()
    assert cfg["machine"]["field_mm"] == [100.0, 100.0] and len(cfg["palette"]) > 60


def test_rejects_bad_files():
    r = c.post("/api/v1/projects", files={"file": ("evil.png", b"not an image")})
    assert r.status_code == 415
    r = c.post("/api/v1/projects", files={"file": ("x.svg", b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>')})
    assert r.status_code == 415
    r = c.post("/api/v1/projects", files={"file": ("x.exe", b"MZ....")})
    assert r.status_code == 415


def test_full_flow_and_access_control():
    p = upload("badge.png")
    pid, tok = p["project_id"], p["token"]
    H = {"Authorization": f"Bearer {tok}"}
    assert c.get(f"/api/v1/projects/{pid}").status_code == 401
    assert c.get(f"/api/v1/projects/{pid}", headers={"Authorization": "Bearer wrong"}).status_code == 404
    # Export before digitize is refused
    assert c.get(f"/api/v1/projects/{pid}/export/pes", headers=H).status_code == 409
    # Too big for SE600 -> validation error, no PES
    c.patch(f"/api/v1/projects/{pid}/design", json={"width_mm": 130}, headers=H)
    r = c.post(f"/api/v1/projects/{pid}/digitize", headers=H).json()
    assert not r["validation"]["valid"] and "field" in r["validation"]["errors"][0]
    assert c.get(f"/api/v1/projects/{pid}/export/pes", headers=H).status_code == 409
    # Fits
    c.patch(f"/api/v1/projects/{pid}/design", json={"width_mm": 80}, headers=H)
    oid = p["objects"][0]["id"]
    st = c.patch(f"/api/v1/projects/{pid}/objects/{oid}", json={"kind": "fill", "settings": {"angle": 30, "density_mm": 0.45}}, headers=H).json()
    assert st["objects"][0]["resolved_kind"] == "fill"
    # Applique is a pro feature
    assert c.patch(f"/api/v1/projects/{pid}/objects/{oid}", json={"kind": "applique"}, headers=H).status_code == 403
    r = c.post(f"/api/v1/projects/{pid}/digitize", headers=H).json()
    assert r["validation"]["valid"], r["validation"]
    sc = r["validation"]["size_check"]
    assert sc["status"] == "PASS" and abs(sc["actual_width_mm"] - 80) <= 0.5, sc
    pes = c.get(f"/api/v1/projects/{pid}/export/pes", headers=H)
    assert pes.status_code == 200 and pes.content[:4] == b"#PES"
    # Change after digitize -> export blocked until re-digitized
    c.patch(f"/api/v1/projects/{pid}/objects/{oid}", json={"settings": {"angle": 60}}, headers=H)
    assert c.get(f"/api/v1/projects/{pid}/export/pes", headers=H).status_code == 409
    c.post(f"/api/v1/projects/{pid}/digitize", headers=H)
    pdf = c.get(f"/api/v1/projects/{pid}/export/spec-sheet.pdf", headers=H)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    open("/tmp/spec.pdf", "wb").write(pdf.content)
    assert c.post(f"/api/v1/projects/{pid}/save", headers=H).json()["saved"]
    assert c.delete(f"/api/v1/projects/{pid}", headers=H).status_code == 204


def test_pro_access_applique_and_order():
    tok = c.post("/api/v1/access", json={"code": "pro-test-code"}).json()["access_token"]
    assert c.post("/api/v1/access", json={"code": "nope-nope"}).status_code == 403
    A = {"X-ZES-Access": tok}
    p = upload("star.svg", A)
    assert p["tier"] == "professional"
    pid = p["project_id"]
    H = {"Authorization": f"Bearer {p['token']}"}
    ids = [o["id"] for o in p["objects"]]
    c.patch(f"/api/v1/projects/{pid}/objects/{ids[0]}", json={"kind": "applique"}, headers=H)
    c.patch(f"/api/v1/projects/{pid}/objects/{ids[-1]}", json={"kind": "running", "settings": {"repeats": 3}}, headers=H)
    c.patch(f"/api/v1/projects/{pid}/colors/{p['objects'][1]['color_index']}", json={"thread_hex": "#0a55a3"}, headers=H)
    c.put(f"/api/v1/projects/{pid}/order", json={"order": ids[::-1]}, headers=H)
    r = c.post(f"/api/v1/projects/{pid}/digitize", headers=H).json()
    assert r["validation"]["valid"], r["validation"]
    labels = [t["label"] for t in r["stats"]["threads"]]
    assert "placement" in labels and "tack-down" in labels
    pes = c.get(f"/api/v1/projects/{pid}/export/pes", headers=H).content
    with tempfile.NamedTemporaryFile(suffix=".pes") as f:
        f.write(pes); f.flush()
        pat = pyembroidery.read(f.name)
    assert len(pat.threadlist) == len(r["stats"]["threads"])
    open("/tmp/applique.pes", "wb").write(pes)


def test_jpg_and_pdf_upload():
    upload("wordmark.jpg")
    import pymupdf
    doc = pymupdf.open(); page = doc.new_page(width=300, height=200)
    page.draw_rect(pymupdf.Rect(30, 30, 270, 170), color=(0, 0, 0.6), fill=(0, 0, 0.6))
    page.draw_circle((150, 100), 40, color=(1, 1, 0), fill=(1, 1, 0))
    data = doc.tobytes()
    r = c.post("/api/v1/projects", files={"file": ("logo.pdf", data)})
    assert r.status_code == 201, r.text
    assert len(r.json()["objects"]) >= 2


def test_size_lock_and_machine_view():
    """Requested size must equal the machine-read PES size (the SE600 50% bug guard)."""
    from app.engine import machine_check
    p = upload("badge.png")
    pid, H = p["project_id"], {"Authorization": f"Bearer {p['token']}"}
    for w in (20, 44):
        c.patch(f"/api/v1/projects/{pid}/design", json={"width_mm": w}, headers=H)
        r = c.post(f"/api/v1/projects/{pid}/digitize", headers=H).json()
        assert r["validation"]["valid"], r["validation"]["errors"]
        pes = c.get(f"/api/v1/projects/{pid}/export/pes", headers=H).content
        mv = machine_check.read(pes)
        assert abs(mv["width_mm"] - w) <= 0.5 and mv["ended"]
        assert abs(mv["header_w_mm"] - mv["width_mm"]) <= 0.3
        # Brother origin: stream starts at the top-left corner, no negative coordinates
        assert abs(mv["min_x_mm"]) <= 0.05 and abs(mv["min_y_mm"]) <= 0.05


def test_half_size_file_fails_verification():
    """A PES whose stitches are half the requested size must not pass."""
    import pyembroidery as pe
    from app.engine import export
    pat = pe.EmbPattern()
    pat.add_thread(pe.EmbThread())
    for x, y in ((-110, -110), (110, -110), (110, 110), (-110, 110), (-110, -110)):
        pat.add_stitch_absolute(pe.STITCH, x, y)
    pat.add_command(pe.END)
    v = export.validate_pes(export.write_pes(pat), requested={"width_mm": 44.0, "height_mm": 44.4, "controlling": "width"})
    assert not v["valid"] and v["size_check"]["status"] == "FAIL"
    assert v["size_check"]["actual_width_mm"] == 22.0


def test_centered_origin_file_is_rejected():
    """The exact defect seen on the SE600: stitch stream centered on its start point."""
    import pyembroidery as pe, tempfile, os
    from app.engine import export
    pat = pe.EmbPattern(); pat.add_thread(pe.EmbThread())
    for x, y in ((-200, -200), (200, -200), (200, 200), (-200, 200), (-200, -200)):
        pat.add_stitch_absolute(pe.STITCH, x, y)
    pat.add_command(pe.END)
    with tempfile.TemporaryDirectory() as td:
        fp = os.path.join(td, "bad.pes"); pe.write_pes(pat, fp, {"version": 6}); bad = open(fp, "rb").read()
    v = export.validate_pes(bad, requested={"width_mm": 40, "height_mm": 40, "controlling": "width"})
    assert not v["valid"] and any("top-left" in e for e in v["errors"])
    good = export.validate_pes(export.write_pes(pat), requested={"width_mm": 40, "height_mm": 40, "controlling": "width"})
    assert good["valid"], good["errors"]


def test_writing_pes_does_not_move_preview():
    """Regression: write_pes/stats must not shift the centered preview pattern."""
    import pyembroidery as pe
    from app.engine import export
    pat = pe.EmbPattern(); pat.add_thread(pe.EmbThread())
    for x, y in ((-200, -200), (200, -200), (200, 200), (-200, 200)):
        pat.add_stitch_absolute(pe.STITCH, x, y)
    pat.add_command(pe.END)
    before = pat.bounds()
    export.write_pes(pat); export.stats(pat, [])
    assert pat.bounds() == before
