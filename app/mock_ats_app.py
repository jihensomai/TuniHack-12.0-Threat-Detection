"""TalentHub — ATS FICTIF de démonstration, branché sur l'API Revela par HTTP.

Montre comment un vrai ATS (Workable, Greenhouse…) intègre Revela : à chaque candidature, l'ATS envoie le CV
à `POST /analyze` avec sa clé API (en-tête `X-API-Key`), puis range le candidat selon le verdict.
Aucun import du moteur : uniquement des appels HTTP, comme un client externe.

Lancer :  streamlit run app/mock_ats_app.py      (l'API doit tourner : uvicorn api.main:app --port 8000)
Variables : REVELA_API_URL (défaut http://localhost:8000), REVELA_API_KEY (clé envoyée à l'API).
"""
from __future__ import annotations

import base64
import html
import os
import time
from pathlib import Path

import requests
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
TIMEOUT_S = 90
START_CMD = "uvicorn api.main:app --port 8000"

st.set_page_config(page_title="TalentHub — Recrutement", page_icon="💼", layout="wide")

st.markdown(
    """
<style>
:root { --th-violet: #8B5CF6; --th-cyan: #22D3EE; --th-line: rgba(255,255,255,.10); --th-muted: #9ca3c4; }
.block-container, [data-testid="stMainBlockContainer"] { padding-top: 3.6rem; max-width: 1360px; }
.stApp .th-title { font-size: 2.1rem; font-weight: 800; letter-spacing: -.02em; margin: 0; }
.th-title span { background: linear-gradient(90deg, var(--th-violet), var(--th-cyan)); -webkit-background-clip: text;
  background-clip: text; color: transparent; }
.th-sub { color: var(--th-muted); margin: 2px 0 18px; }
.th-count { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; margin: 8px 0 18px; }
.th-count div { border: 1px solid var(--th-line); border-radius: 14px; padding: 12px 16px; background: rgba(255,255,255,.03); }
.th-count b { display: block; font-size: 1.8rem; line-height: 1.1; }
.th-count small { color: var(--th-muted); }
.th-col { font-weight: 700; padding: 8px 12px; border-radius: 12px; margin-bottom: 10px; border: 1px solid var(--th-line);
  background: linear-gradient(90deg, rgba(139,92,246,.18), rgba(34,211,238,.08)); }
.th-badge { display: inline-block; font-size: .75rem; font-weight: 700; padding: 2px 9px; border-radius: 999px; margin-right: 6px; }
.th-red { background: rgba(239,68,68,.15); color: #fca5a5; border: 1px solid rgba(239,68,68,.5); }
.th-green { background: rgba(34,197,94,.13); color: #86efac; border: 1px solid rgba(34,197,94,.45); }
.th-yellow { background: rgba(234,179,8,.14); color: #fde047; border: 1px solid rgba(234,179,8,.5); }
.th-grey { background: rgba(148,163,184,.14); color: #cbd5e1; border: 1px solid rgba(148,163,184,.4); }
.th-brand { background: linear-gradient(90deg, rgba(139,92,246,.25), rgba(34,211,238,.18)); color: #e9d5ff;
  border: 1px solid rgba(139,92,246,.55); }
.th-api { font-family: ui-monospace, Consolas, monospace; font-size: .74rem; color: var(--th-muted); }
.th-dot { display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 6px; }
</style>
""",
    unsafe_allow_html=True,
)


# --------------------------------------------------------------------------------------- API client
def api_health(url: str) -> bool:
    try:
        return requests.get(f"{url.rstrip('/')}/health", timeout=3).ok
    except requests.RequestException:
        return False


def api_analyze(url: str, key: str, name: str, data: bytes) -> dict:
    """POST /analyze comme le ferait un ATS. Renvoie {report, status, seconds, error}."""
    t0 = time.perf_counter()
    try:
        r = requests.post(f"{url.rstrip('/')}/analyze", files={"file": (name, data, "application/pdf")},
                          headers={"X-API-Key": key} if key else {}, timeout=TIMEOUT_S)
    except requests.ConnectionError:
        return {"report": None, "status": None, "seconds": 0.0,
                "error": f"API Revela injoignable sur {url}. Démarrez-la : {START_CMD}"}
    except requests.Timeout:
        return {"report": None, "status": None, "seconds": TIMEOUT_S, "error": f"Délai dépassé ({TIMEOUT_S} s)."}
    secs = time.perf_counter() - t0
    if r.status_code == 401:
        return {"report": None, "status": 401, "seconds": secs, "error": "Clé API refusée (401) : vérifiez REVELA_API_KEY."}
    if not r.ok:
        return {"report": None, "status": r.status_code, "seconds": secs, "error": f"Erreur API {r.status_code} : {r.text[:200]}"}
    try:
        return {"report": r.json(), "status": r.status_code, "seconds": secs, "error": None}
    except ValueError:
        return {"report": None, "status": r.status_code, "seconds": secs, "error": "Réponse API illisible."}


# ------------------------------------------------------------------------------------------ sidebar
def find_logo() -> Path | None:
    for pattern in ("assets/revela-app-icon.png", "**/revela-logo*.png"):
        hits = sorted(p for p in ROOT.glob(pattern) if ".venv" not in p.parts)
        if hits:
            return hits[0]
    return None


# Les widgets portent une « génération » : Réinitialiser en crée de nouveaux, revenus à leurs valeurs par défaut.
GEN = st.session_state.setdefault("gen", 0)

with st.sidebar:
    logo = find_logo()
    if logo:
        st.image(str(logo), width=72)
    st.markdown('<span class="th-badge th-brand">🛡️ Protégé par Revela</span>', unsafe_allow_html=True)
    st.write("")
    protection = st.toggle("🛡️ Protection Revela", value=True, key=f"prot-{GEN}")
    job = st.text_area("Offre d'emploi", "Développeur Python junior — Tunis", height=80, key=f"job-{GEN}")
    api_url = st.text_input("URL de l'API Revela", os.getenv("REVELA_API_URL", "http://localhost:8000"))
    api_key = st.text_input("Clé API Revela", os.getenv("REVELA_API_KEY", ""), type="password",
                            help="Envoyée dans l'en-tête X-API-Key de chaque appel.")
    up = api_health(api_url)
    st.markdown(f'<span class="th-dot" style="background:{"#22c55e" if up else "#ef4444"}"></span>'
                f'API {"en ligne" if up else "hors ligne"}', unsafe_allow_html=True)
    if not up:
        st.caption(f"Démarrer : `{START_CMD}`")
    st.divider()
    if st.button("🔄 Réinitialiser", use_container_width=True):
        st.session_state.clear()
        st.session_state["gen"] = GEN + 1
        st.rerun()

# --------------------------------------------------------------------------------------------- main
st.markdown('<div class="th-title">Talent<span>Hub</span> — Recrutement</div>', unsafe_allow_html=True)
st.markdown(f'<div class="th-sub">ATS de démonstration branché sur l\'API Revela · Poste : <b>{html.escape(job)}</b></div>',
            unsafe_allow_html=True)

cands: list[dict] = st.session_state.setdefault("candidates", [])

with st.container(border=True):
    files = st.file_uploader("📥 Nouvelles candidatures", type=["pdf"], accept_multiple_files=True,
                             key=f"up-{GEN}-{st.session_state.get('upload_round', 0)}")
    received = st.button("Recevoir les candidatures", type="primary")
    if received and not files:
        st.warning("Ajoutez au moins un CV (PDF).")
    if received and files:
        for f in files:
            data = f.getvalue()
            cand = {"name": f.name, "size": len(data), "report": None, "error": None, "status": None,
                    "seconds": 0.0, "protected": protection, "time": time.strftime("%H:%M:%S")}
            if protection:
                with st.spinner(f"Revela analyse le CV… ({f.name})"):
                    cand.update(api_analyze(api_url, api_key, f.name, data))
            cands.append(cand)
        st.session_state["upload_round"] = st.session_state.get("upload_round", 0) + 1  # vide l'uploader
        st.rerun()

errors = [c for c in cands if c["error"]]
if errors:
    st.error(errors[-1]["error"])


def column_of(c: dict) -> str:
    if c["report"] is None:
        return "received"
    return "review" if c["report"]["verdict"] == "red" else "preselect"


alerts = sum(column_of(c) == "review" for c in cands)
pre = sum(column_of(c) == "preselect" for c in cands)
st.markdown(f'<div class="th-count"><div><b>{len(cands)}</b><small>candidatures reçues</small></div>'
            f'<div><b style="color:#fca5a5">{alerts}</b><small>alertes Revela</small></div>'
            f'<div><b style="color:#86efac">{pre}</b><small>présélectionnées</small></div></div>', unsafe_allow_html=True)


def badge(c: dict) -> str:
    if c["report"] is None:
        why = "erreur API" if c["error"] else "non vérifié"
        return f'<span class="th-badge th-grey">{why}</span>'
    v = c["report"]["verdict"]
    if v == "red":
        return '<span class="th-badge th-red">⛔ instruction cachée</span>'
    if v == "orange":
        return '<span class="th-badge th-green">✅ sain</span><span class="th-badge th-yellow">⚠️ à surveiller</span>'
    return '<span class="th-badge th-green">✅ aucun contenu caché</span>'


def card(c: dict, idx: int) -> None:
    with st.container(border=True):
        st.markdown(f"**{html.escape(c['name'])}**")
        st.markdown(badge(c), unsafe_allow_html=True)
        rep = c["report"]
        if c["protected"] and (rep is not None or c["status"]):
            lat = f" · moteur {rep['latency_ms']} ms" if rep else ""
            st.markdown(f'<span class="th-api">POST /analyze · X-API-Key · {c["status"] or "—"} · '
                        f'{c["seconds"]:.1f} s{lat}</span>', unsafe_allow_html=True)
        else:
            st.markdown(f'<span class="th-api">reçu à {c["time"]} · {c["size"] // 1024} Ko · aucun appel API</span>',
                        unsafe_allow_html=True)
        if rep is None:
            return
        flagged = [f for f in rep.get("findings", []) if f.get("severity") != "green"]
        if flagged:
            with st.expander("Voir la preuve", expanded=False):
                for i, f in enumerate(flagged, start=1):
                    where = f"page {f['page']}" if f.get("page") else "hors page (métadonnées, annotation…)"
                    st.markdown(f"**{i}. {where}**")
                    st.markdown("> " + html.escape(f.get("hidden_text", ""))[:600].replace("\n", "\n> "))
                    st.caption(f.get("explanation", ""))
                for p, b64 in enumerate(rep.get("overlay_png_b64") or [], start=1):
                    try:
                        st.image(base64.b64decode(b64), caption=f"Page {p} — zones cachées encadrées",
                                 use_container_width=True)
                    except Exception:
                        st.caption(f"Page {p} : image illisible.")
        with st.expander("Texte vu par l'humain (envoyé à l'IA de tri)"):
            st.text(rep.get("clean_text") or "(vide)")


cols = st.columns(3)
titles = {"received": "📥 Reçu (non vérifié)", "review": "⚠️ À vérifier par un RH", "preselect": "✅ Présélection"}
for col, key in zip(cols, titles):
    with col:
        st.markdown(f'<div class="th-col">{titles[key]}</div>', unsafe_allow_html=True)
        group = [(i, c) for i, c in enumerate(cands) if column_of(c) == key]
        if not group:
            st.caption("—")
        for i, c in group:
            card(c, i)
