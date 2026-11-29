import json

from fastapi.testclient import TestClient

from api.main import app
from api.security import SIGNATURE_HEADER, sign, verify_signature

client = TestClient(app)


def test_health():
    assert client.get("/health").json()["status"] == "ok"


def test_analyze_and_clean(clean_pdf):
    r = client.post("/analyze", files={"file": ("cv.pdf", clean_pdf, "application/pdf")}, params={"overlay": False})
    assert r.status_code == 200 and r.json()["verdict"] == "green"
    r = client.post("/clean", files={"file": ("cv.pdf", clean_pdf, "application/pdf")})
    assert "Jane Doe" in r.text


def test_unsupported_format():
    r = client.post("/analyze", files={"file": ("cv.docx", b"PK..", "application/octet-stream")})
    assert r.status_code == 415


def test_api_key(monkeypatch, clean_pdf):
    monkeypatch.setenv("BASIRA_API_KEY", "s3cret")
    files = {"file": ("cv.pdf", clean_pdf, "application/pdf")}
    assert client.post("/clean", files=files).status_code == 401
    assert client.post("/clean", files=files, headers={"X-API-Key": "s3cret"}).status_code == 200


def test_hmac():
    body = b'{"applicant_id": 1}'
    assert verify_signature(body, sign(body, "k"), "k")
    assert not verify_signature(body, sign(body, "other"), "k")
    assert not verify_signature(body, None, "k")


def test_webhook_rejects_bad_signature(monkeypatch):
    monkeypatch.setenv("BASIRA_WEBHOOK_SECRET", "k")
    body = json.dumps({"applicant_id": 1, "ats": "mock"}).encode()
    r = client.post("/webhook", content=body, headers={SIGNATURE_HEADER: "sha256=bad"})
    assert r.status_code == 401
