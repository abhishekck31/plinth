import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "packages" / "importer" / "tests"))

import synth


def test_import_dxf_and_pdf(client, user, tmp_path):
    dxf = tmp_path / "Sharma House.dxf"
    synth.write_dxf(dxf)
    r = client.post("/api/plans/import", files={"file": (dxf.name, dxf.read_bytes(), "application/dxf")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["report"]["ok"]
    plan = body["plan"]
    assert plan["name"] == "Sharma House"
    assert len(plan["levels"][0]["walls"]) == 5
    assert {x["name"] for x in plan["levels"][0]["rooms"]} == {"Living Room", "Bedroom"}

    pdf = tmp_path / "house.pdf"
    synth.write_pdf(pdf, scale=100)
    r = client.post(
        "/api/plans/import", files={"file": ("house.pdf", pdf.read_bytes(), "application/pdf")}, data={"scale": "100"}
    )
    assert r.status_code == 200, r.text
    assert r.json()["plan"]["meta"]["source"]["scale"] == "1:100 as given"


def test_import_refuses_images_and_needs_a_login(client, user):
    r = client.post("/api/plans/import", files={"file": ("plan.png", b"\x89PNG\r\n\x1a\n...", "image/png")})
    assert r.status_code == 415
    client.post("/api/auth/logout")
    r = client.post("/api/plans/import", files={"file": ("plan.pdf", b"%PDF-1.4", "application/pdf")})
    assert r.status_code == 401


def test_import_reports_unreadable_drawings(client, user):
    r = client.post("/api/plans/import", files={"file": ("plan.pdf", b"%PDF-1.4 broken", "application/pdf")})
    assert r.status_code == 422
