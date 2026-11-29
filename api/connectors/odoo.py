"""Connecteur Odoo Recruitment 17 (XML-RPC) : lire les CV, poser un tag ⚠️ et une note interne.

Variables : ODOO_URL (http://localhost:8069), ODOO_DB, ODOO_USER, ODOO_PASSWORD (mot de passe ou clé API).

Deux modes d'intégration :
1. Webhook : action automatisée Odoo 17 « À la création » sur hr.applicant → « Envoyer une notification
   webhook » vers http://basira-api:8000/webhook (charge utile : `_id`, `_model`).
2. Polling (plus simple, sans configuration Odoo) :  python -m api.connectors.odoo --poll
"""
from __future__ import annotations

import base64
import os
import time
import xmlrpc.client

from . import TAG_NAME, report_to_ats


class OdooConnector:
    def __init__(self, url: str | None = None, db: str | None = None, user: str | None = None, password: str | None = None):
        self.url = (url or os.getenv("ODOO_URL", "http://localhost:8069")).rstrip("/")
        self.db = db or os.getenv("ODOO_DB", "basira")
        self.user = user or os.getenv("ODOO_USER", "admin")
        self.password = password or os.getenv("ODOO_PASSWORD", "admin")
        common = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/common")
        self.uid = common.authenticate(self.db, self.user, self.password, {})
        if not self.uid:
            raise PermissionError("Authentification Odoo refusée (vérifier ODOO_DB / ODOO_USER / ODOO_PASSWORD)")
        self.models = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/object", allow_none=True)

    def _x(self, model: str, method: str, *args, **kwargs):
        return self.models.execute_kw(self.db, self.uid, self.password, model, method, list(args), kwargs)

    # --- Interface ATSConnector ---
    def get_cv_files(self, applicant_id: int) -> list[tuple[str, bytes]]:
        atts = self._x("ir.attachment", "search_read",
                       [["res_model", "=", "hr.applicant"], ["res_id", "=", applicant_id]],
                       fields=["name", "datas", "mimetype"])
        return [(a["name"], base64.b64decode(a["datas"])) for a in atts
                if a.get("datas") and (a["mimetype"] == "application/pdf" or a["mimetype"].startswith("image/"))]

    def add_tag(self, applicant_id: int, tag: str = TAG_NAME) -> None:
        ids = self._x("hr.applicant.category", "search", [["name", "=", tag]], limit=1)
        tag_id = ids[0] if ids else self._x("hr.applicant.category", "create", {"name": tag, "color": 1})  # 1 = rouge
        self._x("hr.applicant", "write", [applicant_id], {"categ_ids": [(4, tag_id)]})

    def add_note(self, applicant_id: int, text: str) -> None:
        # Note interne (non envoyée au candidat).
        self._x("hr.applicant", "message_post", [applicant_id], body=text,
                message_type="comment", subtype_xmlid="mail.mt_note")

    def add_note_html(self, applicant_id: int, html_body: str) -> None:
        """Note interne mise en forme (Odoo 17 : body_is_html)."""
        self._x("hr.applicant", "message_post", [applicant_id], body=html_body, body_is_html=True,
                message_type="comment", subtype_xmlid="mail.mt_note")

    def flag_blocked(self, applicant_id: int) -> None:
        """Pastille rouge sur la carte du candidat (état « bloqué » du kanban)."""
        try:
            self._x("hr.applicant", "write", [applicant_id], {"kanban_state": "blocked"})
        except xmlrpc.client.Fault:
            pass

    # --- Polling ---
    def new_applicant_ids(self, after_id: int = 0) -> list[int]:
        return self._x("hr.applicant", "search", [["id", ">", after_id]], order="id asc")


def poll(interval_s: float = 10.0) -> None:
    from basira import analyze

    odoo = OdooConnector()
    last = max(odoo.new_applicant_ids(0), default=0)  # ne traite que les nouvelles candidatures
    print(f"[revela] polling Odoo {odoo.url} à partir de la candidature #{last}")
    while True:
        for aid in odoo.new_applicant_ids(last):
            for name, data in odoo.get_cv_files(aid):
                report = analyze(data, name, with_overlay=False)
                report_to_ats(odoo, aid, report)
                print(f"[revela] candidature #{aid} {name} → {report.verdict}")
            last = aid
        time.sleep(interval_s)


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--poll", action="store_true")
    ap.add_argument("--interval", type=float, default=10.0)
    args = ap.parse_args()
    if args.poll:
        poll(args.interval)
