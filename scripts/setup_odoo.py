"""Configure Odoo Recruitment (vrai ATS open source) pour appeler l'API Revela.

    python scripts/setup_odoo.py [--webhook-url http://host.docker.internal:8000/webhook]

Prérequis : Odoo 17 lancé (docker compose up -d db odoo) et la base créée avec les modules
`hr_recruitment` et `base_automation` (voir README, section « Démo avec Odoo »).

Ce script (idempotent) :
1. crée le poste « Développeur Python junior — Tunis » ;
2. crée l'action automatisée Odoo « Revela : analyser le CV » : dès qu'un CV (pièce jointe principale) est
   ajouté à une candidature, Odoo envoie un webhook à l'API Revela (`POST /webhook`, `_id` de la candidature).
   L'API récupère le CV dans Odoo (XML-RPC), l'analyse, puis pose le tag ⚠️ et une note interne.
"""
from __future__ import annotations

import argparse
import os
import time
import xmlrpc.client

JOB_NAME = "Développeur Python junior — Tunis"
AUTOMATION_NAME = "Revela : analyser le CV"


def connect(url: str, db: str, user: str, password: str, wait_s: int = 120):
    common = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/common")
    for _ in range(wait_s):
        try:
            uid = common.authenticate(db, user, password, {})
            if uid:
                break
        except (ConnectionError, OSError, xmlrpc.client.Fault):
            pass
        time.sleep(1)
    else:
        raise SystemExit(f"Odoo injoignable ou authentification refusée ({url}, base {db})")
    models = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/object", allow_none=True)

    def x(model, method, *args, **kw):
        return models.execute_kw(db, uid, password, model, method, list(args), kw)

    return x


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=os.getenv("ODOO_URL", "http://localhost:8069"))
    ap.add_argument("--db", default=os.getenv("ODOO_DB", "basira"))
    ap.add_argument("--user", default=os.getenv("ODOO_USER", "admin"))
    ap.add_argument("--password", default=os.getenv("ODOO_PASSWORD", "admin"))
    ap.add_argument("--webhook-url", default=os.getenv("REVELA_WEBHOOK_URL", "http://host.docker.internal:8000/webhook"))
    a = ap.parse_args()
    x = connect(a.url.rstrip("/"), a.db, a.user, a.password)

    # 1. poste
    job = x("hr.job", "search", [["name", "=", JOB_NAME]], limit=1)
    job_id = job[0] if job else x("hr.job", "create", {"name": JOB_NAME, "no_of_recruitment": 2})
    print(f"poste #{job_id} : {JOB_NAME}")

    # 2. action automatisée → webhook : dès qu'un fichier est attaché à une candidature, quelle que soit la
    #    manière (trombone, message, e-mail, formulaire de candidature). Charge utile : _model, _id, res_id.
    model_id = x("ir.model", "search", [["model", "=", "ir.attachment"]], limit=1)[0]
    res_fields = x("ir.model.fields", "search", [["model", "=", "ir.attachment"], ["name", "in", ["res_id", "res_model"]]])
    old = x("base.automation", "search", [["name", "=", AUTOMATION_NAME]])
    if old:
        x("base.automation", "unlink", old)
    auto_id = x("base.automation", "create", {
        "name": AUTOMATION_NAME, "model_id": model_id, "active": True, "trigger": "on_create",
        "filter_domain": "[('res_model', '=', 'hr.applicant')]",
    })
    x("ir.actions.server", "create", {
        "name": "Revela : webhook /webhook",
        "model_id": model_id,
        "state": "webhook",
        "webhook_url": a.webhook_url,
        "webhook_field_ids": [(6, 0, res_fields)],
        "base_automation_id": auto_id,
        "usage": "base_automation",
    })
    print(f"action automatisée #{auto_id} → {a.webhook_url} (déclencheur : fichier attaché à une candidature)")

    # 3. utilisateur « Revela » : les notes et tags posés par l'API apparaissent signés Revela, avec son avatar
    gid = x("ir.model.data", "check_object_reference", "hr_recruitment", "group_hr_recruitment_manager")[1]
    users = x("res.users", "search", [["login", "=", REVELA_LOGIN]], limit=1)
    vals = {"name": "Revela", "login": REVELA_LOGIN, "password": REVELA_PASSWORD, "email": "revela@revela.local",
            "groups_id": [(4, gid)], "image_1920": revela_avatar()}
    if users:
        x("res.users", "write", users, vals)
        uid = users[0]
    else:
        uid = x("res.users", "create", vals)
    print(f"utilisateur Revela #{uid} (login {REVELA_LOGIN}) : à mettre dans ODOO_USER / ODOO_PASSWORD de l'API")

    # 4. tag rouge « ⚠️ Revela » (et suppression de l'ancien nom du projet)
    tag = os.getenv("BASIRA_TAG", "⚠️ Revela")
    ids = x("hr.applicant.category", "search", [["name", "=", tag]], limit=1)
    if ids:
        x("hr.applicant.category", "write", ids, {"color": 1})
    else:
        x("hr.applicant.category", "create", {"name": tag, "color": 1})
    old = x("hr.applicant.category", "search", [["name", "ilike", "Basira"]])  # anciens tags (ancien nom du projet)
    if old:
        x("hr.applicant.category", "unlink", old)
    print(f"tag « {tag} » en rouge")


REVELA_LOGIN = os.getenv("REVELA_ODOO_LOGIN", "revela")
REVELA_PASSWORD = os.getenv("REVELA_ODOO_PASSWORD", "revela")


def revela_avatar(size: int = 256) -> str:
    """Avatar Revela : disque dégradé violet → cyan avec un « R » (PNG en base64)."""
    import base64
    import io

    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (size, size), (139, 92, 246))
    px = img.load()
    for yy in range(size):
        for xx in range(size):
            t = (xx + yy) / (2 * size)
            px[xx, yy] = (int(139 + (34 - 139) * t), int(92 + (211 - 92) * t), int(246 + (238 - 246) * t))
    d = ImageDraw.Draw(img)
    font = None
    for f in ("arialbd.ttf", "C:/Windows/Fonts/arialbd.ttf", "DejaVuSans-Bold.ttf"):
        try:
            font = ImageFont.truetype(f, int(size * .6))
            break
        except OSError:
            continue
    d.text((size / 2, size / 2), "R", fill="white", font=font or ImageFont.load_default(), anchor="mm")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


if __name__ == "__main__":
    main()
