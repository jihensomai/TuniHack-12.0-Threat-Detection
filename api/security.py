"""Sécurité de l'API : clé API (en-tête X-API-Key) et signature HMAC-SHA256 des webhooks.

Variables d'environnement :
- BASIRA_API_KEY         : si définie, exigée sur /analyze et /clean.
- BASIRA_WEBHOOK_SECRET  : si définie, la signature `X-Basira-Signature: sha256=<hex>` est exigée sur /webhook.
Si elles ne sont pas définies (développement local), le contrôle est désactivé et un avertissement est journalisé.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os

from fastapi import Header, HTTPException, Request, status

log = logging.getLogger("basira.security")
SIGNATURE_HEADER = "X-Basira-Signature"


def sign(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def verify_signature(body: bytes, signature: str | None, secret: str) -> bool:
    return bool(signature) and hmac.compare_digest(sign(body, secret), signature)


def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    expected = os.getenv("BASIRA_API_KEY")
    if not expected:
        log.warning("BASIRA_API_KEY non définie : API ouverte (dev uniquement)")
        return
    if not x_api_key or not hmac.compare_digest(x_api_key, expected):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Clé API invalide")


async def require_webhook_signature(request: Request) -> bytes:
    """Renvoie le corps brut après vérification de la signature HMAC."""
    body = await request.body()
    secret = os.getenv("BASIRA_WEBHOOK_SECRET")
    if not secret:
        log.warning("BASIRA_WEBHOOK_SECRET non définie : webhook non signé accepté (dev uniquement)")
        return body
    if not verify_signature(body, request.headers.get(SIGNATURE_HEADER), secret):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Signature du webhook invalide")
    return body
