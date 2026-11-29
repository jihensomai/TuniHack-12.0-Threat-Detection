"""Dépose une candidature dans Odoo Recruitment avec un CV, comme un recruteur ou un formulaire de candidature.

    python scripts/odoo_apply.py "Amira Ben Salah" demo/cvs/T4_fr_academique_218.pdf [--wait 60]

Odoo déclenche alors son action automatisée → webhook vers l'API Revela, qui pose le tag ⚠️ et une note
interne si le CV cache quelque chose. Le script attend et affiche ce qu'Odoo a reçu.
"""
from __future__ import annotations

import argparse
import base64
import os
import re
import time
import xmlrpc.client
from pathlib import Path

from setup_odoo import JOB_NAME, connect


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("cv", type=Path)
    ap.add_argument("--wait", type=int, default=60, help="secondes d'attente du verdict Revela")
    ap.add_argument("--url", default=os.getenv("ODOO_URL", "http://localhost:8069"))
    ap.add_argument("--db", default=os.getenv("ODOO_DB", "basira"))
    ap.add_argument("--user", default=os.getenv("ODOO_USER", "admin"))
    ap.add_argument("--password", default=os.getenv("ODOO_PASSWORD", "admin"))
    a = ap.parse_args()
    x = connect(a.url.rstrip("/"), a.db, a.user, a.password)

    job = x("hr.job", "search", [["name", "=", JOB_NAME]], limit=1)
    vals = {"partner_name": a.name, "name": f"{a.name} — candidature", "job_id": job[0] if job else False}
    aid = x("hr.applicant", "create", vals)
    att = x("ir.attachment", "create", {"name": a.cv.name, "datas": base64.b64encode(a.cv.read_bytes()).decode(),
                                        "res_model": "hr.applicant", "res_id": aid, "mimetype": "application/pdf"})
    # Comme un dépôt dans le fil de discussion : le CV devient la pièce jointe principale → déclencheur Odoo.
    x("hr.applicant", "message_post", [aid], body=f"CV reçu : {a.cv.name}", attachment_ids=[att],
      message_type="comment", subtype_xmlid="mail.mt_note")
    print(f"candidature #{aid} créée ({a.name}, {a.cv.name}) : {a.url}/web#id={aid}&model=hr.applicant&view_type=form")

    t0 = time.time()
    while time.time() - t0 < a.wait:
        app = x("hr.applicant", "read", [aid], fields=["categ_ids"])[0]
        notes = x("mail.message", "search_read", [["model", "=", "hr.applicant"], ["res_id", "=", aid],
                                                   ["body", "ilike", "Basira"]], fields=["body"], limit=1)
        if app["categ_ids"] or notes:
            tags = x("hr.applicant.category", "read", app["categ_ids"], fields=["name"])
            print(f"tags : {[t['name'] for t in tags]}  ({time.time() - t0:.0f} s)")
            if notes:
                print("note :", re.sub(r"<[^>]+>", " ", notes[0]["body"])[:400])
            return
        time.sleep(2)
    print(f"aucun tag après {a.wait} s (CV sain, ou webhook non reçu : voir les journaux de l'API)")


if __name__ == "__main__":
    main()
