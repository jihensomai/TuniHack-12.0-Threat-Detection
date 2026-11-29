"""API Basira (FastAPI) : /analyze, /clean, /webhook, /health. Propriétaire : M5.

Lancer :  uvicorn api.main:app --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
import time

from fastapi import BackgroundTasks, Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse

from basira import ENGINE_VERSION, analyze
from basira.schemas import Report

from .connectors import get_connector, report_to_ats
from .security import require_api_key, require_webhook_signature

MAX_BYTES = 10 * 1024 * 1024
log = logging.getLogger("basira.api")

app = FastAPI(
    title="Basira API",
    version=ENGINE_VERSION,
    description="Détection des instructions cachées (invisibles pour l'humain, lisibles par l'IA) dans les CV.",
)


async def _read(file: UploadFile) -> bytes:
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "Fichier trop volumineux (10 Mo max)")
    if not data:
        raise HTTPException(400, "Fichier vide")
    return data


async def _analyze(data: bytes, filename: str, **kw) -> Report:
    try:
        return await run_in_threadpool(analyze, data, filename, **kw)
    except ValueError as e:
        raise HTTPException(415, str(e)) from e


@app.get("/health")
def health():
    return {"status": "ok", "engine_version": ENGINE_VERSION}


@app.post("/analyze", response_model=Report, dependencies=[Depends(require_api_key)])
async def analyze_endpoint(file: UploadFile = File(...), overlay: bool = True):
    return await _analyze(await _read(file), file.filename or "document.pdf", with_overlay=overlay)


@app.post("/clean", response_class=PlainTextResponse, dependencies=[Depends(require_api_key)])
async def clean_endpoint(file: UploadFile = File(...)):
    report = await _analyze(await _read(file), file.filename or "document.pdf", with_overlay=False)
    return report.clean_text


# Un même CV n'est analysé qu'une fois par candidature (Odoo envoie un webhook à la création ET à l'ajout du CV).
_DONE: set[tuple[int, str]] = set()
_DONE_LOCK = threading.Lock()
RETRY_DELAYS_S = (1.5, 1.5, 2, 2, 3, 3, 4, 5)


def _claim(applicant_id: int, name: str, data: bytes) -> bool:
    key = (applicant_id, hashlib.sha256(data).hexdigest())
    with _DONE_LOCK:
        if key in _DONE:
            return False
        _DONE.add(key)
        return True


def _process_later(ats_name: str | None, applicant_id: int) -> None:
    """Le webhook part AVANT la validation de la transaction Odoo : le CV n'est pas encore visible.
    On répond tout de suite (Odoo valide), puis on va chercher le CV quelques secondes plus tard."""
    ats = get_connector(ats_name)
    for delay in RETRY_DELAYS_S:
        time.sleep(delay)
        files = ats.get_cv_files(applicant_id)
        if files:
            for name, data in files:
                if _claim(applicant_id, name, data):
                    report = analyze(data, name, with_overlay=False)
                    report_to_ats(ats, applicant_id, report)
                    log.info("candidature #%s (différé) : %s → %s", applicant_id, name, report.verdict)
            return
    log.info("candidature #%s : aucun CV après %.0f s", applicant_id, sum(RETRY_DELAYS_S))


@app.post("/webhook")
async def webhook(background: BackgroundTasks, body: bytes = Depends(require_webhook_signature)):
    """Événement ATS « nouvelle candidature ».

    Accepte {"applicant_id": 12, "ats": "odoo"|"mock"} ou la charge utile d'une action automatisée
    Odoo 17 ({"_id": 12, "_model": "hr.applicant", ...}).
    """
    try:
        payload = json.loads(body or b"{}")
    except json.JSONDecodeError as e:
        raise HTTPException(400, "JSON invalide") from e
    if payload.get("_model") == "ir.attachment":  # règle Odoo sur les pièces jointes : la candidature est res_id
        applicant_id = payload.get("res_id")
    else:
        applicant_id = payload.get("applicant_id") or payload.get("_id") or payload.get("id")
    if not isinstance(applicant_id, int):
        raise HTTPException(422, "applicant_id manquant")

    ats = await run_in_threadpool(get_connector, payload.get("ats"))
    files = await run_in_threadpool(ats.get_cv_files, applicant_id)
    if not files:
        background.add_task(_process_later, payload.get("ats"), applicant_id)
        return {"applicant_id": applicant_id, "results": [], "status": "queued"}
    results = []
    for name, data in files:
        if not _claim(applicant_id, name, data):
            continue
        report = await _analyze(data, name, with_overlay=False)
        await run_in_threadpool(report_to_ats, ats, applicant_id, report)
        # Zéro stockage : on ne renvoie que le verdict, jamais le contenu du CV.
        results.append({"filename": name, "verdict": report.verdict, "findings": len(report.findings),
                        "latency_ms": report.latency_ms})
    log.info("candidature #%s : %s", applicant_id, results)
    return {"applicant_id": applicant_id, "results": results}
