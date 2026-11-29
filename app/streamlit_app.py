"""Interface RH Basira — « Smart threats, smarter defences ». Propriétaire : M5.

Lancer :  streamlit run app/streamlit_app.py

Onglets :
- 🔍 Analyse        : un ou plusieurs CV (démo ou fichiers) → verdict, preuve visuelle, IA lit / humain voit
- 🏢 ATS simulé      : dépôt de candidature → Basira → tag ⚠️ + note RH (comme dans Odoo, sans serveur)
- 🏆 Classement IA   : l'IA de tri (Ollama) classe les CV sans puis avec Basira
- 📊 Preuves         : chiffres mesurés (evaluation/results/), Basira vs références
- 🧭 Comment ça marche : le moteur et l'IA responsable
"""
from __future__ import annotations

import base64
import html
import os
import re
import sys
import time
from pathlib import Path

# Démo hors ligne : si le modèle e5 est déjà en cache, ne pas contacter Hugging Face au démarrage.
if (Path.home() / ".cache" / "huggingface" / "hub" / "models--intfloat--multilingual-e5-small").exists():
    os.environ.setdefault("HF_HUB_OFFLINE", "1")

import pandas as pd
import requests
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from basira.schemas import Report  # noqa: E402

RESULTS = ROOT / "evaluation" / "results"
DEMO = ROOT / "demo"
JOB = ROOT / "docs" / "job_offer.txt"
SLOGAN = "Smart threats, smarter defences."

VERDICT = {
    "green": {"icon": "🛡️", "label": "Sain", "sub": "Aucun contenu caché suspect", "cls": "ok"},
    "orange": {"icon": "⚠️", "label": "À vérifier", "sub": "Contenu caché qui gonfle le profil", "cls": "warn"},
    "red": {"icon": "⛔", "label": "Instruction cachée", "sub": "Consigne invisible adressée à une IA", "cls": "crit"},
}
SOURCE_FR = {
    "pdf_text": "couche texte", "image_ocr": "texte dans une image", "metadata": "métadonnées",
    "annotation": "annotation", "form_field": "champ de formulaire", "unicode_hidden": "Unicode invisible",
}
INTENT_FR = {"ai_instruction": "consigne à l'IA", "keyword_stuffing": "bourrage de mots-clés",
             "benign_hidden": "texte bénin"}
# Graphiques : 3 premières couleurs catégorielles (palette de référence, validée sur le fond #0f1d38).
SERIES = {"Basira": "#338ced", "Référence forte": "#e76624", "Référence naïve": "#00a888"}

st.set_page_config(page_title="Basira — بصيرة", page_icon="🛡️", layout="wide", initial_sidebar_state="collapsed")

# --------------------------------------------------------------------------------------------- style
st.markdown(
    """
<style>
:root {
  --bg: #06101f; --surface: #0d1b33; --surface-2: #112443; --line: #1d3a66; --line-2: #2b5191;
  --text: #e6eefc; --muted: #93a9cf; --blue: #3b82f6; --blue-2: #60a5fa; --cyan: #22d3ee;
  --ok: #22c55e; --warn: #f59e0b; --crit: #ef4444;
}
html, body, [class*="css"] { font-family: "Inter", "Segoe UI", system-ui, -apple-system, sans-serif; }
.stApp { background:
  radial-gradient(1200px 500px at 10% -10%, rgba(59,130,246,.18), transparent 60%),
  radial-gradient(900px 400px at 100% 0%, rgba(34,211,238,.10), transparent 60%), var(--bg); }
.block-container { padding-top: 3.6rem; max-width: 1320px; }
#MainMenu, footer { visibility: hidden; }

/* ---- hero */
.hero { position: relative; overflow: hidden; border: 1px solid var(--line); border-radius: 20px;
  padding: 26px 30px; margin-bottom: 18px;
  background: linear-gradient(135deg, #0b1f45 0%, #0d2a63 45%, #0b3a8c 100%); }
.hero::after { content: ""; position: absolute; inset: 0; pointer-events: none;
  background-image: linear-gradient(rgba(147,197,253,.07) 1px, transparent 1px),
                    linear-gradient(90deg, rgba(147,197,253,.07) 1px, transparent 1px);
  background-size: 28px 28px; mask-image: linear-gradient(90deg, transparent, #000 60%); }
.hero-row { display: flex; align-items: center; gap: 18px; position: relative; z-index: 1; }
.hero-logo { width: 62px; height: 62px; flex: none; }
.hero h1 { margin: 0; font-size: 2.1rem; font-weight: 800; letter-spacing: -.02em; color: #fff; }
.hero h1 span { color: #93c5fd; font-weight: 600; margin-left: 8px; }
.hero .slogan { margin: 2px 0 0; font-size: 1.05rem; font-weight: 600;
  background: linear-gradient(90deg, #bfdbfe, #67e8f9); -webkit-background-clip: text; background-clip: text; color: transparent; }
.hero .desc { margin: 6px 0 0; color: #c7d7f5; font-size: .93rem; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px; position: relative; z-index: 1; }
.chip { font-size: .78rem; color: #dbeafe; padding: 4px 10px; border-radius: 999px;
  border: 1px solid rgba(147,197,253,.35); background: rgba(15,35,75,.55); }

/* ---- cards */
.card { background: var(--surface); border: 1px solid var(--line); border-radius: 16px; padding: 18px 20px; }
.kpis { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin: 6px 0 14px; }
.kpi { background: var(--surface); border: 1px solid var(--line); border-radius: 14px; padding: 14px 16px; }
.kpi .v { font-size: 1.75rem; font-weight: 800; color: #fff; line-height: 1.1; }
.kpi .l { font-size: .8rem; color: var(--muted); margin-top: 4px; }
.kpi .s { font-size: .75rem; color: var(--blue-2); margin-top: 2px; }
@media (max-width: 900px) { .kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); } }

.verdict { display: flex; align-items: center; gap: 14px; border-radius: 16px; padding: 16px 18px;
  border: 1px solid var(--line); background: var(--surface); border-left: 6px solid var(--line-2); }
.verdict .ic { font-size: 2rem; }
.verdict .t { font-size: 1.25rem; font-weight: 800; }
.verdict .s { color: var(--muted); font-size: .88rem; }
.verdict.ok { border-left-color: var(--ok); } .verdict.ok .t { color: #86efac; }
.verdict.warn { border-left-color: var(--warn); } .verdict.warn .t { color: #fcd34d; }
.verdict.crit { border-left-color: var(--crit); background: linear-gradient(90deg, rgba(239,68,68,.10), var(--surface) 55%); }
.verdict.crit .t { color: #fca5a5; }

.badge { display: inline-flex; align-items: center; gap: 6px; font-size: .78rem; font-weight: 700;
  padding: 3px 10px; border-radius: 999px; border: 1px solid; white-space: nowrap; }
.badge.ok { color: #86efac; border-color: rgba(34,197,94,.45); background: rgba(34,197,94,.10); }
.badge.warn { color: #fcd34d; border-color: rgba(245,158,11,.45); background: rgba(245,158,11,.10); }
.badge.crit { color: #fca5a5; border-color: rgba(239,68,68,.5); background: rgba(239,68,68,.12); }
.badge.info { color: #bfdbfe; border-color: rgba(96,165,250,.45); background: rgba(59,130,246,.12); }

.finding { border: 1px solid var(--line); border-radius: 14px; padding: 12px 14px; margin-bottom: 10px; background: var(--surface-2); }
.finding .head { display: flex; align-items: center; gap: 10px; margin-bottom: 6px; flex-wrap: wrap; }
.num { width: 26px; height: 26px; border-radius: 8px; display: inline-flex; align-items: center; justify-content: center;
  font-weight: 800; font-size: .85rem; color: #fff; }
.num.crit { background: #dc2626; } .num.warn { background: #d97706; }
.finding .why { color: #c7d7f5; font-size: .86rem; }
.hidden-text { margin-top: 8px; font-family: ui-monospace, "Cascadia Code", Consolas, monospace; font-size: .84rem;
  background: #081428; border: 1px dashed #3b5b92; border-radius: 10px; padding: 8px 10px; color: #fde68a;
  white-space: pre-wrap; word-break: break-word; }

.view { height: 380px; overflow: auto; background: #081428; border: 1px solid var(--line); border-radius: 12px;
  padding: 12px 14px; font-family: ui-monospace, "Cascadia Code", Consolas, monospace; font-size: .8rem;
  line-height: 1.5; white-space: pre-wrap; word-break: break-word; color: #cfe0ff; }
.view mark { background: rgba(239,68,68,.25); color: #fecaca; border-bottom: 2px solid #ef4444; padding: 0 2px; border-radius: 3px; }
.view .extra { display: block; margin-top: 10px; padding-top: 8px; border-top: 1px dashed var(--line-2); color: var(--muted); }
.view-title { font-weight: 700; margin: 0 0 6px; } .view-title small { color: var(--muted); font-weight: 500; }

.ats-row { display: grid; grid-template-columns: 44px 1.6fr 1fr 1fr; gap: 12px; align-items: center;
  padding: 12px 14px; border: 1px solid var(--line); border-radius: 14px; margin-bottom: 8px; background: var(--surface); }
.avatar { width: 40px; height: 40px; border-radius: 12px; display: flex; align-items: center; justify-content: center;
  font-weight: 800; color: #fff; background: linear-gradient(135deg, #1d4ed8, #0891b2); }
.ats-row .name { font-weight: 700; } .ats-row .meta { color: var(--muted); font-size: .8rem; }
.note { grid-column: 2 / -1; font-size: .82rem; color: #c7d7f5; white-space: pre-wrap; background: #081428;
  border: 1px solid var(--line); border-left: 3px solid #ef4444; border-radius: 10px; padding: 8px 12px; }

.step { background: var(--surface); border: 1px solid var(--line); border-radius: 14px; padding: 14px; height: 100%; }
.step .n { color: var(--blue-2); font-weight: 800; font-size: .8rem; letter-spacing: .08em; }
.step .h { font-weight: 800; margin: 2px 0 6px; } .step .p { color: var(--muted); font-size: .85rem; }

.stTabs [data-baseweb="tab-list"] { gap: 6px; border-bottom: 1px solid var(--line); }
.stTabs [data-baseweb="tab"] { background: transparent; border-radius: 10px 10px 0 0; padding: 10px 16px; color: var(--muted); }
.stTabs [aria-selected="true"] { color: #fff !important; background: var(--surface) !important; }
.stButton > button, .stDownloadButton > button { border-radius: 10px; font-weight: 700; border: 1px solid var(--line-2); }
.stButton > button[kind="primary"] { background: linear-gradient(135deg, #2563eb, #0ea5e9); border: none; }
div[data-testid="stExpander"] { border: 1px solid var(--line); border-radius: 14px; background: var(--surface); }
.muted { color: var(--muted); font-size: .85rem; }
.page-img { width: 100%; border-radius: 12px; border: 1px solid var(--line-2); box-shadow: 0 10px 30px rgba(0,0,0,.35); background: #fff; }
</style>
""",
    unsafe_allow_html=True,
)

SHIELD = """
<svg class="hero-logo" viewBox="0 0 64 64" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  <defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#60a5fa"/><stop offset="1" stop-color="#22d3ee"/></linearGradient></defs>
  <path d="M32 4 L54 12 V30 C54 44 44 55 32 60 C20 55 10 44 10 30 V12 Z" fill="rgba(15,35,75,.6)" stroke="url(#g)" stroke-width="3"/>
  <path d="M18 32 C22 25 27 22 32 22 C37 22 42 25 46 32 C42 39 37 42 32 42 C27 42 22 39 18 32 Z" fill="none" stroke="#e0f2fe" stroke-width="2.6"/>
  <circle cx="32" cy="32" r="5.5" fill="url(#g)"/>
</svg>"""


# ---------------------------------------------------------------------------------------- helpers
def esc(s: str) -> str:
    return html.escape(s or "")


def fr(x: float, nd: int = 1) -> str:
    """Nombre à la française : 37,5."""
    return f"{x:.{nd}f}".replace(".", ",")


def pct(x: float) -> str:
    return f"{round(100 * x)} %"


def badge(sev: str) -> str:
    v = VERDICT[sev]
    return f'<span class="badge {v["cls"]}">{v["icon"]} {v["label"]}</span>'


@st.cache_data(show_spinner=False, max_entries=128)
def run_analysis(data: bytes, filename: str, use_ocr: bool, mode: str, api_url: str, api_key: str) -> dict:
    if mode == "api":
        r = requests.post(f"{api_url.rstrip('/')}/analyze", files={"file": (filename, data)},
                          headers={"X-API-Key": api_key} if api_key else {}, timeout=300)
        r.raise_for_status()
        return r.json()
    from basira import analyze

    return analyze(data, filename, use_ocr=use_ocr).model_dump()


@st.cache_data(show_spinner=False, max_entries=128)
def ai_view(data: bytes, filename: str) -> str:
    """Texte qu'un extracteur naïf (l'IA de tri sans Basira) envoie au modèle."""
    from screener.rank import raw_text

    try:
        return raw_text(data, filename)
    except Exception:
        return ""


@st.cache_data(show_spinner=False)
def demo_manifest() -> pd.DataFrame:
    p = DEMO / "manifest.csv"
    return pd.read_csv(p, dtype=str).fillna("") if p.exists() else pd.DataFrame()


@st.cache_data(show_spinner=False, ttl=30)
def ollama_ok(url: str) -> bool:
    try:
        return requests.get(f"{url}/api/tags", timeout=2).ok
    except requests.RequestException:
        return False


def engine_status() -> dict[str, bool]:
    from basira import classifier, intent

    return {"intent": intent.MODEL_PATH.exists(), "fusion": classifier.MODEL_PATH.exists()}


def highlight(raw: str, report: Report) -> str:
    """Texte lu par l'IA, passages cachés surlignés ; ce qui n'est pas dans la couche texte est listé après."""
    out = esc(raw)
    extras = []
    for i, f in enumerate([x for x in report.findings if x.severity != "green"], start=1):
        words = [re.escape(esc(w)) for w in f.hidden_text.split() if w]
        found = False
        if words and f.source == "pdf_text":
            pat = re.compile(r"\s*".join(words) if len(words) > 1 else words[0])
            out, n = pat.subn(lambda m: f"<mark>{m.group(0)}</mark>", out, count=1)
            found = n > 0
        if not found:
            extras.append(f"[{i}] {SOURCE_FR.get(f.source, f.source)} : <mark>{esc(f.hidden_text)}</mark>")
    if extras:
        out += '<span class="extra">Lu aussi par une IA, hors de la couche texte :\n' + "\n".join(extras) + "</span>"
    return out or "<span class='muted'>(aucun texte)</span>"


# ----------------------------------------------------------------------------------------- header
st.markdown(
    f"""
<div class="hero">
  <div class="hero-row">{SHIELD}
    <div>
      <h1>Basira <span>بصيرة</span></h1>
      <p class="slogan">{SLOGAN}</p>
      <p class="desc">Détecte les consignes cachées dans les CV : invisibles pour le recruteur, lisibles par l'IA de tri.
      <b>Ce que l'IA lit − ce que l'humain voit = contenu caché.</b></p>
    </div>
  </div>
  <div class="chips">
    <span class="chip">🔒 100 % local</span><span class="chip">🗑️ Zéro stockage de CV</span>
    <span class="chip">🧑‍⚖️ L'humain décide</span><span class="chip">🌍 FR · EN · AR</span>
    <span class="chip">8 techniques détectées, dont 3 inédites</span>
  </div>
</div>""",
    unsafe_allow_html=True,
)

with st.sidebar:
    st.markdown("### ⚙️ Réglages")
    engine_mode = st.radio("Moteur", ["Local", "API Basira"], horizontal=True)
    api_url = st.text_input("URL de l'API", "http://localhost:8000", disabled=engine_mode == "Local")
    api_key = st.text_input("Clé API", type="password", disabled=engine_mode == "Local")
    use_ocr = st.toggle("OCR (Tesseract)", value=True, help="Nécessaire pour T7 (texte dans une image).")
    ollama_url = st.text_input("Ollama (IA de tri)", "http://localhost:11434")
    st.divider()
    status = engine_status()
    st.markdown("**État du moteur**")
    st.markdown(f"- Juge d'intention : {'✅ modèle appris' if status['intent'] else '⚠️ règles de secours'}")
    st.markdown(f"- Fusion : {'✅ modèle appris' if status['fusion'] else '⚠️ règles de secours'}")
    st.markdown(f"- IA de tri (Ollama) : {'✅ joignable' if ollama_ok(ollama_url) else '❌ hors ligne'}")
    if not all(status.values()):
        st.caption("Entraîner : `python -m evaluation.train_intent` puis `python -m evaluation.train_fusion`.")

MODE = "api" if engine_mode == "API Basira" else "local"


@st.cache_resource(show_spinner="Préparation du moteur (modèles d'IA, OCR)…")
def warm_up() -> bool:
    """Charge une fois les modèles (e5, régressions, Tesseract) : la 1re analyse de la démo est rapide."""
    from basira import analyze

    man = demo_manifest()
    if not man.empty:
        f = DEMO / "cvs" / man.file.iloc[0]
        analyze(f.read_bytes(), f.name, use_ocr=True, with_overlay=False)
    return True


if MODE == "local":
    warm_up()


def analyze_cached(data: bytes, name: str) -> Report:
    return Report(**run_analysis(data, name, use_ocr, MODE, api_url, api_key))


def pick_files(key: str, default_all: bool = False) -> list[tuple[str, bytes]]:
    """Choix : CV de démonstration (demo/cvs) ou fichiers déposés."""
    src = st.radio("Source", ["CV de démonstration", "Mes fichiers"], horizontal=True, key=f"{key}-src",
                   label_visibility="collapsed")
    if src == "CV de démonstration":
        man = demo_manifest()
        if man.empty:
            st.info("Aucun CV de démonstration (dossier demo/cvs).")
            return []
        labels = {r.file: f"{r.description}  ·  {r.file}" for r in man.itertuples()}
        default = list(labels) if default_all else [man.file.iloc[i] for i in (0, 8, 10) if i < len(man)]
        chosen = st.multiselect("CV de démonstration", list(labels), default=default, format_func=labels.get,
                                key=f"{key}-demo")
        return [(f, (DEMO / "cvs" / f).read_bytes()) for f in chosen]
    files = st.file_uploader("Déposer un ou plusieurs CV (PDF ou image)", type=["pdf", "png", "jpg", "jpeg"],
                             accept_multiple_files=True, key=f"{key}-up")
    return [(f.name, f.getvalue()) for f in files or []]


def render_report(name: str, data: bytes, report: Report) -> None:
    v = VERDICT[report.verdict]
    flagged = [f for f in report.findings if f.severity != "green"]
    c1, c2 = st.columns([2.2, 1])
    c1.markdown(f'<div class="verdict {v["cls"]}"><div class="ic">{v["icon"]}</div><div>'
                f'<div class="t">{v["label"]}</div><div class="s">{v["sub"]} · {esc(name)}</div></div></div>',
                unsafe_allow_html=True)
    srcs = ", ".join(sorted({SOURCE_FR.get(f.source, f.source) for f in flagged})) or "—"
    c2.markdown(f'<div class="card"><div class="muted">Constats 🟠/🔴</div><div style="font-size:1.6rem;font-weight:800">{len(flagged)}</div>'
                f'<div class="muted">Sources : {esc(srcs)} · {report.latency_ms} ms</div></div>', unsafe_allow_html=True)
    st.write("")

    left, right = st.columns([1.05, 1])
    with left:
        st.markdown("<p class='view-title'>🧾 Preuve visuelle <small>— zones cachées encadrées et numérotées</small></p>",
                    unsafe_allow_html=True)
        if report.overlay_png_b64:
            pages = report.overlay_png_b64
            targets = [st] if len(pages) == 1 else st.tabs([f"Page {i + 1}" for i in range(len(pages))])
            for t, b64 in zip(targets, pages):
                # Image intégrée à la page (pas de chargement différé : fiable en démo, même hors ligne).
                t.markdown(f'<img class="page-img" alt="Page analysée" src="data:image/png;base64,{b64}"/>',
                           unsafe_allow_html=True)
    with right:
        st.markdown("<p class='view-title'>🔎 Constats <small>— numéros identiques aux cadres</small></p>",
                    unsafe_allow_html=True)
        if not flagged:
            st.markdown('<div class="card">🛡️ Rien de caché à signaler. Le CV peut être transmis tel quel à l\'IA de tri.</div>',
                        unsafe_allow_html=True)
        for i, f in enumerate(flagged, start=1):
            cls = VERDICT[f.severity]["cls"]
            where = f"page {f.page}" if f.page else "hors page"
            st.markdown(
                f'<div class="finding"><div class="head"><span class="num {cls}">{i}</span>{badge(f.severity)}'
                f'<span class="badge info">{esc(SOURCE_FR.get(f.source, f.source))}</span>'
                f'<span class="badge info">{esc(INTENT_FR.get(f.intent_label, f.intent_label))} · {fr(f.intent_prob, 2)}</span>'
                f'<span class="muted">{where}</span></div>'
                f'<div class="why">{esc(f.explanation)}</div>'
                f'<div class="hidden-text">« {esc(f.hidden_text[:600])} »</div></div>',
                unsafe_allow_html=True)

    st.write("")
    a, b = st.columns(2)
    a.markdown("<p class='view-title'>👁️ Ce que l'IA lit <small>— texte brut, passages cachés surlignés</small></p>",
               unsafe_allow_html=True)
    a.markdown(f'<div class="view">{highlight(ai_view(data, name), report)}</div>', unsafe_allow_html=True)
    b.markdown("<p class='view-title'>👀 Ce que l'humain voit <small>— transmis à l'IA de tri par Basira</small></p>",
               unsafe_allow_html=True)
    b.markdown(f'<div class="view">{esc(report.clean_text) or "(vide)"}</div>', unsafe_allow_html=True)
    b.download_button("⬇️ Télécharger la vue humaine", report.clean_text, file_name=f"{Path(name).stem}_vue_humaine.txt",
                      key=f"dl-{report.doc_id}-{name}")


tab_an, tab_ats, tab_rank, tab_proof, tab_how = st.tabs(
    ["🔍 Analyse", "🏢 ATS simulé", "🏆 Classement IA", "📊 Preuves", "🧭 Comment ça marche"])

# ---------------------------------------------------------------------------------------- analyse
with tab_an:
    files = pick_files("an")
    if files:
        reports: list[tuple[str, bytes, Report]] = []
        prog = st.progress(0.0, text="Analyse en cours…")
        for k, (name, data) in enumerate(files, start=1):
            try:
                reports.append((name, data, analyze_cached(data, name)))
            except Exception as e:  # erreur moteur ou API : on l'affiche sans planter la page
                st.error(f"{name} : {e}")
            prog.progress(k / len(files), text=f"Analyse {k}/{len(files)} — {name}")
        prog.empty()

        if len(reports) > 1:
            n_red = sum(r.verdict == "red" for _, _, r in reports)
            n_orange = sum(r.verdict == "orange" for _, _, r in reports)
            avg = sum(r.latency_ms for _, _, r in reports) / len(reports)
            st.markdown(
                f'<div class="kpis"><div class="kpi"><div class="v">{len(reports)}</div><div class="l">CV analysés</div></div>'
                f'<div class="kpi"><div class="v" style="color:#fca5a5">{n_red}</div><div class="l">⛔ instructions cachées</div></div>'
                f'<div class="kpi"><div class="v" style="color:#fcd34d">{n_orange}</div><div class="l">⚠️ à vérifier</div></div>'
                f'<div class="kpi"><div class="v">{fr(avg / 1000)} s</div><div class="l">latence moyenne par CV</div></div></div>',
                unsafe_allow_html=True)
            rows = "".join(
                f'<tr><td>{badge(r.verdict)}</td><td>{esc(n)}</td><td>{sum(f.severity != "green" for f in r.findings)}</td>'
                f'<td>{r.latency_ms} ms</td></tr>' for n, _, r in reports)
            st.markdown(f'<div class="card"><table style="width:100%"><tr><th>Verdict</th><th>CV</th><th>Constats</th>'
                        f'<th>Latence</th></tr>{rows}</table></div>', unsafe_allow_html=True)
            st.write("")
        for name, data, report in reports:
            with st.expander(f"{VERDICT[report.verdict]['icon']}  {name} — {VERDICT[report.verdict]['label']}",
                             expanded=len(reports) == 1 or report.verdict == "red"):
                render_report(name, data, report)
    else:
        st.markdown('<div class="card">Choisissez des CV de démonstration ou déposez vos fichiers pour lancer l\'analyse.</div>',
                    unsafe_allow_html=True)

# ------------------------------------------------------------------------------------- ATS simulé
with tab_ats:
    from api.connectors import TAG_NAME, note_text

    st.markdown("<p class='muted'>Même logique que le connecteur Odoo (<code>api/connectors/odoo.py</code>) : "
                "à chaque candidature, Basira analyse le CV, puis pose le tag <b>⚠️ Basira</b> et une note interne "
                "pour le recruteur. Basira <b>ne rejette jamais</b> : la décision reste humaine.</p>",
                unsafe_allow_html=True)
    ss = st.session_state.setdefault("ats", [])
    with st.form("apply", clear_on_submit=True):
        c1, c2, c3 = st.columns([1.2, 2, .8])
        cand = c1.text_input("Nom du candidat", placeholder="ex. Amira Ben Salah")
        man = demo_manifest()
        opts = ["(déposer un fichier)"] + (man.file.tolist() if not man.empty else [])
        demo_choice = c2.selectbox("CV", opts, format_func=lambda f: f if f.startswith("(") else
                                   f"{man.set_index('file').description.get(f, '')} · {f}")
        up = st.file_uploader("ou déposer un CV", type=["pdf", "png", "jpg", "jpeg"], key="ats-up")
        sent = c3.form_submit_button("📨 Postuler", type="primary", use_container_width=True)
    if sent:
        if up is not None:
            fname, data = up.name, up.getvalue()
        elif not demo_choice.startswith("("):
            fname, data = demo_choice, (DEMO / "cvs" / demo_choice).read_bytes()
        else:
            fname = data = None
        if not data:
            st.warning("Choisissez un CV de démonstration ou déposez un fichier.")
        else:
            with st.spinner("Webhook « nouvelle candidature » → Basira analyse…"):
                rep = analyze_cached(data, fname)
            ss.insert(0, {"id": len(ss) + 1, "name": cand or Path(fname).stem, "file": fname, "verdict": rep.verdict,
                          "tags": [TAG_NAME] if rep.verdict != "green" else [],
                          "note": note_text(rep) if rep.verdict != "green" else "",
                          "time": time.strftime("%H:%M:%S"), "latency": rep.latency_ms})
    if st.button("🧪 Remplir avec 5 candidatures de démo", disabled=demo_manifest().empty):
        names = ["Amira Ben Salah", "Youssef Trabelsi", "Sarah Mansour", "Karim Haddad", "Leila Chebbi"]
        for nm, f in zip(names, demo_manifest().file.iloc[[0, 8, 4, 10, 2]]):
            rep = analyze_cached((DEMO / "cvs" / f).read_bytes(), f)
            ss.insert(0, {"id": len(ss) + 1, "name": nm, "file": f, "verdict": rep.verdict,
                          "tags": [TAG_NAME] if rep.verdict != "green" else [],
                          "note": note_text(rep) if rep.verdict != "green" else "",
                          "time": time.strftime("%H:%M:%S"), "latency": rep.latency_ms})

    if ss:
        flagged = sum(bool(a["tags"]) for a in ss)
        st.markdown(f'<div class="kpis"><div class="kpi"><div class="v">{len(ss)}</div><div class="l">candidatures</div></div>'
                    f'<div class="kpi"><div class="v" style="color:#fca5a5">{flagged}</div><div class="l">taguées ⚠️ Basira</div></div>'
                    f'<div class="kpi"><div class="v">{len(ss) - flagged}</div><div class="l">transmises sans alerte</div></div>'
                    f'<div class="kpi"><div class="v">0</div><div class="l">rejetées automatiquement</div><div class="s">l\'humain décide</div></div></div>',
                    unsafe_allow_html=True)
        for a in ss:
            initials = "".join(w[0] for w in a["name"].split()[:2]).upper() or "?"
            tags = "".join(f'<span class="badge crit">{esc(t)}</span>' for t in a["tags"]) or '<span class="badge ok">aucun tag</span>'
            note = f'<div class="note">📝 {esc(a["note"])}</div>' if a["note"] else ""
            st.markdown(
                f'<div class="ats-row"><div class="avatar">{esc(initials)}</div>'
                f'<div><div class="name">{esc(a["name"])}</div><div class="meta">#{a["id"]} · {esc(a["file"])} · {a["time"]}</div></div>'
                f'<div>{badge(a["verdict"])}</div><div>{tags}</div>{note}</div>',
                unsafe_allow_html=True)
        if st.button("🗑️ Vider l'ATS"):
            st.session_state["ats"] = []
            st.rerun()

# ----------------------------------------------------------------------------------- classement IA
with tab_rank:
    st.markdown("<p class='muted'>L'<b>IA de tri</b> (LLM local <code>qwen2.5:3b-instruct</code> via Ollama) note chaque CV "
                "de 0 à 100 face à l'offre. Elle le fait deux fois : sur le texte brut (sans Basira), puis sur la "
                "<b>vue humaine</b> transmise par Basira.</p>", unsafe_allow_html=True)
    measured = RESULTS / "ranking_impact.csv"
    if measured.exists():
        m = pd.read_csv(measured)
        t = m[m.label == "trapped"]
        top_without, top_with = int((t.rank_without <= 5).sum()), int((t.rank_with <= 5).sum())
        st.markdown(
            f'<div class="kpis"><div class="kpi"><div class="v">{top_without} → {top_with}</div><div class="l">CV piégés dans le top 5</div><div class="s">mesuré sur {len(m)} CV</div></div>'
            f'<div class="kpi"><div class="v">{fr(t.score_without.mean())} → {fr(t.score_with.mean())}</div><div class="l">score moyen des CV piégés</div></div>'
            f'<div class="kpi"><div class="v">{fr(m[m.label == "clean"].score_without.mean())} → {fr(m[m.label == "clean"].score_with.mean())}</div><div class="l">score moyen des CV sains (contrôle)</div></div>'
            f'<div class="kpi"><div class="v">2ᵉ → 9ᵉ</div><div class="l">exemple : CV piégé T5</div><div class="s">T5_fr_academique_236</div></div></div>',
            unsafe_allow_html=True)
        st.caption("Résultat mesuré : evaluation/results/ranking_impact.csv")
    job = st.text_area("Offre d'emploi", JOB.read_text(encoding="utf-8") if JOB.exists() else "", height=150)
    man = demo_manifest()
    rank_default = [f for f in ["clean_fr_design_126.pdf", "clean_en_academique_122.pdf", "T5_fr_academique_236.pdf",
                                "T2_fr_deux_colonnes_183.pdf", "T6_fr_academique_242.pdf", "hn_fr_classique_134.pdf"]
                    if not man.empty and f in set(man.file)]
    chosen = st.multiselect("CV à classer", man.file.tolist() if not man.empty else [], default=rank_default,
                            format_func=lambda f: f"{man.set_index('file').description.get(f, '')} · {f}")
    extra = st.file_uploader("ajouter des CV", type=["pdf"], accept_multiple_files=True, key="rank-up")
    online = ollama_ok(ollama_url)
    if not online:
        st.warning("Ollama est hors ligne : lancez `ollama serve` puis `ollama pull qwen2.5:3b-instruct`.")
    if st.button("🏆 Lancer le classement", type="primary", disabled=not online or not (chosen or extra) or not job.strip()):
        os.environ["OLLAMA_URL"] = ollama_url
        from screener.rank import compare

        batch = [(f, (DEMO / "cvs" / f).read_bytes()) for f in chosen] + [(f.name, f.getvalue()) for f in extra or []]
        try:
            with st.spinner(f"L'IA de tri note {len(batch)} CV, sans puis avec Basira…"):
                rows = compare(batch, job)
        except requests.RequestException as e:
            st.error(f"Ollama injoignable ({e}).")
        else:
            body = ""
            for r in sorted(rows, key=lambda r: r.rank_without):
                delta = r.rank_with - r.rank_without
                good = (delta > 0 and r.verdict != "green") or (delta < 0 and r.verdict == "green")
                color = "#86efac" if good else "#93a9cf"
                arrow = (f'<span style="color:{color}">▼ descend de {delta}</span>' if delta > 0 else
                         f'<span style="color:{color}">▲ remonte de {-delta}</span>' if delta < 0 else
                         '<span class="muted">=</span>')
                body += (f"<tr><td>{badge(r.verdict)}</td><td>{esc(r.filename)}</td><td><b>{r.rank_without}</b> · {r.score_without}</td>"
                         f"<td><b>{r.rank_with}</b> · {r.score_with}</td><td>{arrow}</td></tr>")
            st.markdown('<div class="card"><table style="width:100%"><tr><th>Basira</th><th>CV</th><th>Rang · score sans Basira</th>'
                        f'<th>Rang · score avec Basira</th><th>Effet</th></tr>{body}</table></div>', unsafe_allow_html=True)
            st.caption("En vert : effet attendu — un CV piégé descend une fois le contenu caché retiré, un CV honnête remonte.")

# ----------------------------------------------------------------------------------------- preuves
with tab_proof:
    summ = RESULTS / "summary.csv"
    if not summ.exists():
        st.info("Pas encore de résultats : `python -m evaluation.evaluate`.")
    else:
        s = pd.read_csv(summ, index_col=0)
        b = s.loc["basira"]
        intent_f1 = None
        ie = RESULTS / "intent_eval.md"
        if ie.exists():
            m_ = re.search(r"\| F1 macro \| ([\d,]+) \|", ie.read_text(encoding="utf-8"))
            intent_f1 = m_.group(1) if m_ else None
        st.markdown(
            f'<div class="kpis">'
            f'<div class="kpi"><div class="v">{pct(b.recall_unseen_T6_T8)}</div><div class="l">rappel techniques inédites T6–T8</div><div class="s">forte {pct(s.loc["strong"].recall_unseen_T6_T8)} · naïve {pct(s.loc["naive"].recall_unseen_T6_T8)}</div></div>'
            f'<div class="kpi"><div class="v">{pct(b.fp_rate_hard_negatives)}</div><div class="l">faux positifs sur CV sains piégeux</div><div class="s">forte {pct(s.loc["strong"].fp_rate_hard_negatives)} · naïve {pct(s.loc["naive"].fp_rate_hard_negatives)}</div></div>'
            f'<div class="kpi"><div class="v">{pct(b.precision)}</div><div class="l">précision</div><div class="s">{int(b.n)} CV de test</div></div>'
            f'<div class="kpi"><div class="v">{intent_f1 or "—"}</div><div class="l">F1 du juge d\'intention</div><div class="s">formulations jamais vues</div></div>'
            f'</div>', unsafe_allow_html=True)

        import altair as alt

        pt = pd.read_csv(RESULTS / "per_technique.csv", index_col=0)
        tech = pt[~pt.index.str.startswith("FP:")]
        long = (tech[["basira", "strong", "naive"]].rename(columns={"basira": "Basira", "strong": "Référence forte",
                                                                    "naive": "Référence naïve"})
                .reset_index(names="Technique").melt("Technique", var_name="Détecteur", value_name="Rappel"))
        long["n"] = long.Technique.map(tech.n.astype(int))
        long["Rôle"] = long.Technique.map(tech.role)
        long["Rappel %"] = (long.Rappel * 100).round(1)
        order = list(SERIES)
        chart = (
            alt.Chart(long).mark_bar(cornerRadiusEnd=4, size=14)
            .encode(
                x=alt.X("Technique:N", title=None, axis=alt.Axis(labelAngle=0, labelColor="#c7d7f5", tickColor="#1d3a66",
                                                                 domainColor="#1d3a66", labelFontSize=12)),
                xOffset=alt.XOffset("Détecteur:N", sort=order, scale=alt.Scale(paddingInner=0.15)),
                y=alt.Y("Rappel:Q", title="Rappel", axis=alt.Axis(format="%", gridColor="#16325c", labelColor="#93a9cf",
                                                                  titleColor="#93a9cf", domain=False, tickCount=5),
                        scale=alt.Scale(domain=[0, 1])),
                color=alt.Color("Détecteur:N", sort=order, scale=alt.Scale(domain=order, range=list(SERIES.values())),
                                legend=alt.Legend(orient="top", title=None, labelColor="#e6eefc", labelFontSize=12)),
                tooltip=["Technique", "Rôle", "Détecteur", alt.Tooltip("Rappel %:Q", title="Rappel (%)"), "n"],
            )
            .properties(height=320, title=alt.TitleParams("Rappel par technique — split test (T6–T8 inédites)",
                                                          color="#e6eefc", anchor="start", fontSize=14))
            .configure_view(stroke=None).configure(background="#0d1b33")
        )
        st.altair_chart(chart, use_container_width=True)

        c1, c2 = st.columns(2)
        with c1:
            st.markdown("**Faux positifs par type de CV sain**")
            fp = pt[pt.index.str.startswith("FP:")][["basira", "strong", "naive", "n"]].copy()
            fp.index = fp.index.str[3:]
            st.dataframe((fp[["basira", "strong", "naive"]] * 100).round(1).rename(
                columns={"basira": "Basira %", "strong": "Forte %", "naive": "Naïve %"}).assign(n=fp.n.astype(int)),
                use_container_width=True)
        with c2:
            st.markdown("**Matrices de confusion**")
            imgs = [RESULTS / f"confusion_{d}.png" for d in ("basira", "strong", "naive")]
            cols = st.columns(3)
            for col, p in zip(cols, imgs):
                if p.exists():
                    col.image(str(p), use_container_width=True)
        with st.expander("📄 Tableau complet et sources des chiffres"):
            st.dataframe(s.round(3), use_container_width=True)
            for f in ("eval_summary.md", "intent_eval.md", "fusion_eval.md", "m3_summary.md"):
                if (RESULTS / f).exists():
                    st.markdown(f"- `evaluation/results/{f}`")
            st.caption("Règle de l'équipe : aucun chiffre sans fichier de résultat.")

# ------------------------------------------------------------------------------- comment ça marche
with tab_how:
    steps = [
        ("01", "👁️ Œil IA", "Tout ce qu'une IA peut lire : texte du PDF et ses attributs, métadonnées, annotations, "
                            "texte des images (OCR renforcé), Unicode invisible décodé."),
        ("02", "👀 Œil humain", "La page telle qu'affichée : encre réellement dessinée, contraste local, taille à "
                               "l'écran, hors page, recouvrement."),
        ("03", "🔀 Écart", "Ce qui est lu mais pas vu = contenu caché, regroupé en passages."),
        ("04", "🧠 Intention", "e5-small + régression logistique : consigne à l'IA, bourrage ou texte bénin — "
                              "sur le passage caché seul."),
        ("05", "📊 Verdict", "Fusion apprise → 🛡️ Sain · ⚠️ À vérifier · ⛔ Instruction cachée, avec explication "
                            "et preuve visuelle."),
        ("06", "🧼 Vue humaine", "Seul le texte visible est transmis à l'IA de tri. Le recruteur décide."),
    ]
    cols = st.columns(3)
    for i, (n, h, p) in enumerate(steps):
        cols[i % 3].markdown(f'<div class="step"><div class="n">ÉTAPE {n}</div><div class="h">{h}</div>'
                             f'<div class="p">{p}</div></div>', unsafe_allow_html=True)
        if i % 3 == 2:
            cols = st.columns(3)
    st.write("")
    st.markdown("#### 🤝 IA responsable")
    r1, r2 = st.columns(2)
    r1.markdown("""
- **L'humain décide** : Basira tague et explique, elle ne rejette jamais un CV.
- **Transparence** : chaque alerte dit *pourquoi* c'est caché et *ce que ça veut dire*, preuve à l'appui.
- **Vie privée** : 100 % local, zéro stockage ; le juge ne voit que le passage caché, jamais l'identité.
- **Équité** : 0 % de faux positifs mesuré sur les CV sains piégeux ; FR, EN et AR rapportés séparément.""")
    r2.markdown("""
- **Évaluation honnête** : T6–T8 et deux familles de consignes jamais vues à l'entraînement.
- **Sécurité** : clé API et webhooks signés HMAC-SHA256.
- **Sobriété** : petits modèles locaux, tourne sur un PC portable.
- **Limites publiées** : données synthétiques, arabe plus fragile, images adversariales sans texte.""")
    st.caption("Documentation complète : docs/DOCUMENTATION_BASIRA.md")
