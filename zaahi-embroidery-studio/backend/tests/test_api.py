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
    assert 75 < r["stats"]["width_mm"] <= 81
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
