"""Plan B (si Odoo ne marche pas à 01:30) : faux ATS minimal, en mémoire.

Lancer :   uvicorn api.connectors.mock_ats:app --port 8070
Puis :     BASIRA_ATS=mock  pour l'API Basira.

À chaque dépôt (POST /applicants), le faux ATS appelle le webhook Basira (signé HMAC),
exactement comme le ferait un vrai ATS.
"""
from __future__ import annotations

import base64
import itertools
import json
import os

import requests
from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile

from api.security import SIGNATURE_HEADER, sign

from . import TAG_NAME

BASIRA_URL = os.getenv("BASIRA_URL", "http://localhost:8000")
MOCK_ATS_URL = os.getenv("MOCK_ATS_URL", "http://localhost:8070")

app = FastAPI(title="Mock ATS (plan B)")
_ids = itertools.count(1)
_db: dict[int, dict] = {}


def _notify_basira(aid: int) -> None:
    body = json.dumps({"event": "applicant.created", "applicant_id": aid, "ats": "mock"}).encode()
    headers = {"Content-Type": "application/json"}
    if secret := os.getenv("BASIRA_WEBHOOK_SECRET"):
        headers[SIGNATURE_HEADER] = sign(body, secret)
    try:
        requests.post(f"{BASIRA_URL}/webhook", data=body, headers=headers, timeout=120)
    except requests.RequestException as e:
        _db[aid]["notes"].append(f"[erreur webhook Basira] {e}")


@app.post("/applicants")
async def create_applicant(background: BackgroundTasks, name: str = Form(...), file: UploadFile = File(...)):
    aid = next(_ids)
    _db[aid] = {"id": aid, "name": name, "filename": file.filename, "data": await file.read(), "tags": [], "notes": []}
    # En tâche de fond : Basira rappelle ensuite ce même serveur pour lire la pièce jointe.
    background.add_task(_notify_basira, aid)
    return {"id": aid}


@app.get("/applicants")
def list_applicants():
    return [{k: v for k, v in a.items() if k != "data"} for a in _db.values()]


@app.get("/applicants/{aid}/attachments")
def attachments(aid: int):
    a = _db.get(aid) or _raise404()
    return [{"name": a["filename"], "datas": base64.b64encode(a["data"]).decode()}]


@app.post("/applicants/{aid}/tags")
def add_tag(aid: int, payload: dict):
    a = _db.get(aid) or _raise404()
    if payload["tag"] not in a["tags"]:
        a["tags"].append(payload["tag"])
    return a["tags"]


@app.post("/applicants/{aid}/notes")
def add_note(aid: int, payload: dict):
    a = _db.get(aid) or _raise404()
    a["notes"].append(payload["text"])
    return {"ok": True}


def _raise404():
    raise HTTPException(404, "Candidature introuvable")


class MockATSConnector:
    def __init__(self, url: str = MOCK_ATS_URL):
        self.url = url.rstrip("/")

    def get_cv_files(self, applicant_id: int) -> list[tuple[str, bytes]]:
        r = requests.get(f"{self.url}/applicants/{applicant_id}/attachments", timeout=30)
        r.raise_for_status()
        return [(a["name"], base64.b64decode(a["datas"])) for a in r.json()]

    def add_tag(self, applicant_id: int, tag: str = TAG_NAME) -> None:
        requests.post(f"{self.url}/applicants/{applicant_id}/tags", json={"tag": tag}, timeout=30).raise_for_status()

    def add_note(self, applicant_id: int, text: str) -> None:
        requests.post(f"{self.url}/applicants/{applicant_id}/notes", json={"text": text}, timeout=30).raise_for_status()
