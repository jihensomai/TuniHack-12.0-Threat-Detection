"""Revela — interface RH. Propriétaire : M5 (design : refonte Revela).

Lancer :  streamlit run app/streamlit_app.py

Onglets : Scanner · ATS · Classement · Preuves · Méthode.
Le moteur reste le paquet `basira` (ancien nom du projet) ; le produit s'appelle Revela.
"""
from __future__ import annotations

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
BRAND = "Revela"

VERDICT = {
    "green": {"label": "Rien de caché", "sub": "Prêt pour l'IA de tri", "cls": "safe", "icon": "check"},
    "orange": {"label": "À vérifier", "sub": "Du texte caché gonfle le profil", "cls": "warn", "icon": "alert"},
    "red": {"label": "Instruction cachée", "sub": "Une consigne invisible vise l'IA", "cls": "ghost", "icon": "alert"},
}
SOURCE_FR = {
    "pdf_text": "couche texte", "image_ocr": "dans une image", "metadata": "métadonnées",
    "annotation": "annotation", "form_field": "formulaire", "unicode_hidden": "Unicode invisible",
}
INTENT_FR = {"ai_instruction": "consigne à l'IA", "keyword_stuffing": "bourrage", "benign_hidden": "bénin"}
# Graphiques : palette catégorielle validée (scripts/validate_palette.js, mode sombre, surface #0c0e22).
SERIES = {BRAND: "#8b6cf0", "Référence forte": "#1ea6b9", "Référence naïve": "#dc7640"}
CHART_BG = "#0c0e22"

st.set_page_config(page_title=f"{BRAND} — la vérité entre les lignes", page_icon="🛡️", layout="wide",
                   initial_sidebar_state="collapsed")

# ------------------------------------------------------------------------------------------- icônes
ICONS = {
    "ghost": '<path d="M12 3a7 7 0 0 0-7 7v10l2.3-1.6L9.6 20l2.4-1.6 2.4 1.6 2.3-1.6L19 20V10a7 7 0 0 0-7-7Z"/>'
             '<circle cx="9.5" cy="10.5" r="1.1" fill="currentColor" stroke="none"/>'
             '<circle cx="14.5" cy="10.5" r="1.1" fill="currentColor" stroke="none"/>',
    "check": '<path d="M20 6 9 17l-5-5"/>',
    "alert": '<path d="M12 8v5"/><circle cx="12" cy="16.5" r=".6" fill="currentColor"/>'
             '<path d="M10.3 3.9 2.6 17.2A2 2 0 0 0 4.3 20h15.4a2 2 0 0 0 1.7-2.8L13.7 3.9a2 2 0 0 0-3.4 0Z"/>',
    "eye": '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>',
    "scan": '<path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3"/>'
            '<path d="M4 12h16"/>',
    "lock": '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
    "trash": '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
    "minus": '<path d="M5 12h14"/>', "equals": '<path d="M5 9h14M5 15h14"/>',
    "down": '<path d="M12 5v14M6 13l6 6 6-6"/>', "up": '<path d="M12 19V5M6 11l6-6 6 6"/>',
}


def icon(name: str, size: int = 18, cls: str = "") -> str:
    return (f'<svg class="gi-ic {cls}" width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
            f'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" '
            f'aria-hidden="true">{ICONS[name]}</svg>')


# --------------------------------------------------------------------------------------------- style
st.markdown(
    """
<style>
@font-face { font-family: "Sora"; src: url("app/static/Sora.ttf") format("truetype");
  font-weight: 100 800; font-display: swap; }
:root {
  --gi-ink: #07081a; --gi-panel: rgba(255,255,255,.035); --gi-panel-2: rgba(255,255,255,.06);
  --gi-line: rgba(255,255,255,.08); --gi-line-2: rgba(255,255,255,.14);
  --gi-text: #eef0ff; --gi-muted: #9a9fc0; --gi-faint: #6b7096;
  --gi-violet: #a78bfa; --gi-indigo: #818cf8; --gi-sky: #60a5fa; --gi-cyan: #22d3ee;
  --gi-grad: linear-gradient(90deg, #a78bfa 0%, #818cf8 32%, #60a5fa 62%, #22d3ee 100%);
  --gi-safe: #34d399; --gi-warn: #fbbf24; --gi-ghost: #f472b6;
  --gi-display: "Sora", "Segoe UI", system-ui, sans-serif;
  --gi-body: "Segoe UI", system-ui, -apple-system, "Helvetica Neue", sans-serif;
  --gi-mono: ui-monospace, "Cascadia Code", Consolas, monospace;
}
html, body, .stApp, [class*="css"] { font-family: var(--gi-body); color: var(--gi-text); }
.stApp { background:
  radial-gradient(900px 520px at 100% -8%, rgba(139,92,246,.22), transparent 62%),
  radial-gradient(700px 520px at -10% 108%, rgba(20,184,166,.16), transparent 60%),
  var(--gi-ink); background-attachment: fixed; }
[data-testid="stHeader"] { background: transparent; }
.block-container, [data-testid="stMainBlockContainer"] { padding-top: 2.4rem; max-width: 1240px; }
#MainMenu, footer, [data-testid="stDecoration"] { display: none; }
h1, h2, h3, h4 { font-family: var(--gi-display); letter-spacing: -.02em; }
.gi-ic { vertical-align: -3px; flex: none; }
.grad { background: var(--gi-grad); -webkit-background-clip: text; background-clip: text; color: transparent; }
.muted { color: var(--gi-muted); font-size: .9rem; }

/* ---------------- hero */
.gi-hero { display: grid; grid-template-columns: 1.25fr 1fr; gap: 44px; align-items: center; padding: 12px 0 30px; }
.gi-brand { display: inline-flex; align-items: center; gap: 10px; color: var(--gi-muted); font-size: .82rem;
  letter-spacing: .16em; text-transform: uppercase; }
.gi-brand .dot { width: 30px; height: 30px; border-radius: 10px; display: grid; place-items: center;
  background: linear-gradient(135deg, rgba(167,139,250,.25), rgba(34,211,238,.2)); color: #fff;
  border: 1px solid var(--gi-line-2); }
.stApp .gi-title { font-family: var(--gi-display); font-weight: 700; font-size: clamp(2.8rem, 6vw, 4.6rem); line-height: .98;
  letter-spacing: -.045em; margin: 18px 0 6px; color: #f6f6ff; }
.stApp .gi-tag { font-family: var(--gi-display); font-weight: 600; font-size: clamp(1.7rem, 3.6vw, 2.7rem); line-height: 1.08;
  letter-spacing: -.035em; margin: 0; }
.stApp .gi-lede { color: var(--gi-muted); font-size: 1.02rem; max-width: 30rem; margin: 18px 0 0; }

/* specimen : un CV, un faisceau, une ligne cachée qui apparaît */
.gi-paper { position: relative; overflow: hidden; border-radius: 22px; padding: 26px 26px 22px;
  background: linear-gradient(160deg, rgba(255,255,255,.07), rgba(255,255,255,.02));
  border: 1px solid var(--gi-line-2); box-shadow: 0 30px 80px rgba(0,0,0,.45); transform: rotate(1.4deg); }
.gi-paper .who { font-family: var(--gi-display); font-weight: 600; font-size: 1.05rem; }
.gi-paper .role { color: var(--gi-muted); font-size: .8rem; margin-bottom: 16px; }
.gi-bar { height: 7px; border-radius: 6px; background: rgba(255,255,255,.12); margin: 9px 0; }
.gi-ghostline { font-family: var(--gi-mono); font-size: .8rem; margin: 6px 0; padding: 3px 0; white-space: nowrap;
  background: var(--gi-grad); -webkit-background-clip: text; background-clip: text; color: transparent;
  animation: reveal 5s ease-in-out infinite; }
.gi-beam { position: absolute; left: 0; right: 0; height: 64px; top: -70px; pointer-events: none;
  background: linear-gradient(180deg, transparent, rgba(129,140,248,.18) 70%, rgba(34,211,238,.55) 98%, transparent);
  animation: sweep 5s ease-in-out infinite; }
.gi-stamp { position: absolute; right: 18px; bottom: 16px; font-size: .7rem; letter-spacing: .14em; text-transform: uppercase;
  padding: 5px 10px; border-radius: 999px; color: #fbcfe8; border: 1px solid rgba(244,114,182,.5);
  background: rgba(244,114,182,.12); animation: stamp 5s ease-in-out infinite; }
@keyframes sweep { 0% { top: -70px; } 55% { top: 105%; } 100% { top: 105%; } }
@keyframes reveal { 0%, 30% { opacity: .03; filter: blur(2px); } 42%, 88% { opacity: 1; filter: blur(0); } 100% { opacity: .03; } }
@keyframes stamp { 0%, 45% { opacity: 0; transform: scale(.9); } 52%, 88% { opacity: 1; transform: scale(1); } 100% { opacity: 0; } }

.gi-facts { display: flex; gap: 34px; flex-wrap: wrap; margin-top: 26px; }
.gi-fact .v { font-family: var(--gi-display); font-size: 1.7rem; font-weight: 700; letter-spacing: -.03em; }
.gi-fact .l { color: var(--gi-faint); font-size: .78rem; letter-spacing: .04em; }
@media (max-width: 900px) { .gi-hero { grid-template-columns: 1fr; } }

/* ---------------- tabs = pilule (Streamlit >= 1.6x : react-aria) */
.stTabs div:has(> [role="tablist"]) { border: none !important; box-shadow: none !important; }
.stTabs [role="tablist"] { gap: 4px; padding: 5px; border-radius: 999px; width: fit-content; border: 1px solid var(--gi-line);
  background: var(--gi-panel); box-shadow: none !important; }
.stTabs [data-testid="stTab"] { height: 38px; padding: 0 20px; border-radius: 999px; color: var(--gi-muted);
  background: transparent; display: flex; align-items: center; }
.stTabs [data-testid="stTab"] p { font-family: var(--gi-display); font-weight: 500; font-size: .92rem; margin: 0; }
.stTabs [data-testid="stTab"][aria-selected="true"] { color: #fff;
  background: linear-gradient(135deg, rgba(167,139,250,.38), rgba(96,165,250,.26)); }
.stTabs [data-testid="stTab"]:hover { color: #fff; }
.stTabs .react-aria-SelectionIndicator { display: none !important; }
[role="tabpanel"] { padding-top: 26px; }

/* ---------------- contrôles */
.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button { border-radius: 999px; font-weight: 600;
  border: 1px solid var(--gi-line-2); background: var(--gi-panel); color: var(--gi-text); }
.stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primaryFormSubmit"],
[data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primaryFormSubmit"] {
  background: var(--gi-grad) !important; color: #0b0c22 !important; border: none !important; }
[data-baseweb="select"] > div, [data-baseweb="input"] > div, [data-baseweb="textarea"] > div,
[data-testid="stFileUploaderDropzone"] { background: var(--gi-panel) !important; border-color: var(--gi-line) !important; border-radius: 14px !important; }
[data-baseweb="tag"] { background: rgba(167,139,250,.18) !important; border-radius: 999px !important; }
[data-testid="stForm"] { border: 1px solid var(--gi-line); border-radius: 20px; background: var(--gi-panel); }
div[data-testid="stExpander"] details { border: 1px solid var(--gi-line); border-radius: 20px; background: var(--gi-panel); }
[data-testid="stSidebar"] { background: #0a0b20; border-right: 1px solid var(--gi-line); }

/* ---------------- blocs */
.gi-card { background: var(--gi-panel); border: 1px solid var(--gi-line); border-radius: 20px; padding: 18px 20px; }
.gi-label { font-size: .72rem; letter-spacing: .16em; text-transform: uppercase; color: var(--gi-faint); margin: 0 0 10px; }
.gi-stats { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; margin: 4px 0 22px; }
.gi-stat { padding: 18px 20px; border-radius: 20px; background: var(--gi-panel); border: 1px solid var(--gi-line); }
.gi-stat .v { font-family: var(--gi-display); font-size: 2.2rem; font-weight: 700; letter-spacing: -.04em; line-height: 1; }
.gi-stat .l { color: var(--gi-muted); font-size: .82rem; margin-top: 8px; }
.gi-stat .s { color: var(--gi-faint); font-size: .74rem; margin-top: 2px; }
@media (max-width: 900px) { .gi-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); } }

/* verdict */
.gi-verdict { display: flex; align-items: center; gap: 18px; padding: 18px 22px; border-radius: 22px;
  border: 1px solid var(--gi-line); background: var(--gi-panel); margin-bottom: 18px; }
.gi-orb { width: 54px; height: 54px; border-radius: 50%; display: grid; place-items: center; flex: none; color: #0b0c22; }
.gi-verdict .lbl { font-family: var(--gi-display); font-size: 1.5rem; font-weight: 700; letter-spacing: -.03em; }
.gi-verdict .sub { color: var(--gi-muted); font-size: .88rem; }
.gi-verdict .meta { margin-left: auto; text-align: right; color: var(--gi-muted); font-size: .82rem; }
.gi-verdict .meta b { display: block; font-family: var(--gi-display); font-size: 1.6rem; color: var(--gi-text); }
.gi-verdict.safe .gi-orb { background: var(--gi-safe); box-shadow: 0 0 34px rgba(52,211,153,.45); }
.gi-verdict.warn .gi-orb { background: var(--gi-warn); box-shadow: 0 0 34px rgba(251,191,36,.45); }
.gi-verdict.ghost { border-color: rgba(244,114,182,.35);
  background: linear-gradient(100deg, rgba(244,114,182,.12), rgba(167,139,250,.06) 45%, var(--gi-panel)); }
.gi-verdict.ghost .gi-orb { background: linear-gradient(135deg, #f472b6, #a78bfa); box-shadow: 0 0 40px rgba(244,114,182,.5); }

.gi-pill { display: inline-flex; align-items: center; gap: 6px; font-size: .74rem; font-weight: 600; padding: 3px 10px;
  border-radius: 999px; border: 1px solid var(--gi-line-2); color: var(--gi-muted); white-space: nowrap; }
.gi-pill.safe { color: #6ee7b7; border-color: rgba(52,211,153,.4); }
.gi-pill.warn { color: #fcd34d; border-color: rgba(251,191,36,.4); }
.gi-pill.ghost { color: #f9a8d4; border-color: rgba(244,114,182,.45); }
.gi-pill.brand { color: #c4b5fd; border-color: rgba(167,139,250,.45); background: rgba(167,139,250,.1); }

/* constats */
.gi-find { padding: 14px 16px; border-radius: 18px; background: var(--gi-panel); border: 1px solid var(--gi-line); margin-bottom: 10px; }
.gi-find .head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 8px; }
.gi-num { width: 26px; height: 26px; border-radius: 9px; display: grid; place-items: center; font-family: var(--gi-display);
  font-weight: 700; font-size: .85rem; color: #0b0c22; background: var(--gi-grad); }
.gi-num.warn { background: var(--gi-warn); }
.gi-find .why { color: var(--gi-muted); font-size: .84rem; }
.gi-ink { margin-top: 10px; font-family: var(--gi-mono); font-size: .84rem; line-height: 1.5; padding: 10px 12px;
  border-radius: 12px; background: rgba(0,0,0,.28); border: 1px dashed rgba(167,139,250,.35); word-break: break-word; }
.gi-ink span { background: var(--gi-grad); -webkit-background-clip: text; background-clip: text; color: transparent; }

/* deux vues */
.gi-view { height: 360px; overflow: auto; padding: 14px 16px; border-radius: 18px; background: rgba(0,0,0,.28);
  border: 1px solid var(--gi-line); font-family: var(--gi-mono); font-size: .79rem; line-height: 1.6; color: #c9cdea;
  white-space: pre-wrap; word-break: break-word; }
.gi-view mark { background: rgba(167,139,250,.16); color: #e9d5ff; border-radius: 4px; padding: 0 2px;
  box-shadow: 0 0 0 1px rgba(167,139,250,.45), 0 0 18px rgba(167,139,250,.35); }
.gi-view .extra { display: block; margin-top: 12px; padding-top: 10px; border-top: 1px dashed var(--gi-line-2); color: var(--gi-muted); }
.gi-viewhead { display: flex; align-items: center; gap: 8px; font-family: var(--gi-display); font-weight: 600; margin: 0 0 10px; }
.gi-viewhead small { color: var(--gi-faint); font-family: var(--gi-body); font-weight: 400; }
.gi-page { width: 100%; border-radius: 16px; background: #fff; box-shadow: 0 24px 60px rgba(0,0,0,.5); }

/* table */
.gi-table { width: 100%; border-collapse: collapse; font-size: .88rem; }
.gi-table th { text-align: left; font-weight: 500; color: var(--gi-faint); font-size: .72rem; letter-spacing: .12em;
  text-transform: uppercase; padding: 0 10px 10px; }
.gi-table td { padding: 12px 10px; border-top: 1px solid var(--gi-line); }
.gi-rank { font-family: var(--gi-display); font-weight: 700; font-size: 1.1rem; }

/* ATS */
.gi-app { display: grid; grid-template-columns: 46px 1.6fr auto auto; gap: 14px; align-items: center; padding: 14px 16px;
  border-radius: 18px; background: var(--gi-panel); border: 1px solid var(--gi-line); margin-bottom: 10px; }
.gi-av { width: 46px; height: 46px; border-radius: 14px; display: grid; place-items: center; font-family: var(--gi-display);
  font-weight: 700; color: #0b0c22; background: var(--gi-grad); }
.gi-app .name { font-family: var(--gi-display); font-weight: 600; }
.gi-app .meta { color: var(--gi-faint); font-size: .78rem; }
.gi-note { grid-column: 2 / -1; font-size: .8rem; color: var(--gi-muted); white-space: pre-wrap; padding: 10px 12px;
  border-radius: 12px; background: rgba(0,0,0,.25); border-left: 2px solid #f472b6; }

/* méthode */
.gi-eq { display: grid; grid-template-columns: 1fr auto 1fr auto 1fr; gap: 16px; align-items: center; margin: 6px 0 28px; }
.gi-eq .term { padding: 22px; border-radius: 22px; background: var(--gi-panel); border: 1px solid var(--gi-line); text-align: center; }
.gi-eq .term .t { font-family: var(--gi-display); font-weight: 600; font-size: 1.15rem; margin-top: 10px; }
.gi-eq .term .d { color: var(--gi-faint); font-size: .8rem; margin-top: 4px; }
.gi-eq .term.result { border-color: rgba(167,139,250,.45); background: linear-gradient(160deg, rgba(167,139,250,.16), rgba(34,211,238,.06)); }
.gi-eq .op { color: var(--gi-faint); }
.gi-principles { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; }
.gi-principle { padding: 18px; border-radius: 20px; background: var(--gi-panel); border: 1px solid var(--gi-line); }
.gi-principle .t { font-family: var(--gi-display); font-weight: 600; margin-top: 10px; }
.gi-principle .d { color: var(--gi-faint); font-size: .8rem; margin-top: 2px; }
@media (max-width: 900px) { .gi-eq { grid-template-columns: 1fr; } .gi-principles { grid-template-columns: 1fr 1fr; } }

/* ---------------- retouches */
.stButton > button:disabled, [data-testid^="stBaseButton"]:disabled { opacity: .4; filter: grayscale(.6); }
.stMarkdown code, [data-testid="stCaptionContainer"] code { color: #c4b5fd; background: rgba(167,139,250,.12);
  border-radius: 6px; padding: 1px 6px; }
[data-testid="stButtonGroup"] [role="radiogroup"] { gap: 4px; padding: 4px; border-radius: 999px; width: fit-content;
  background: var(--gi-panel); border: 1px solid var(--gi-line); }
[data-testid="stButtonGroup"] button[data-variant="segmented_control"] { border: none !important; border-radius: 999px !important;
  background: transparent; color: var(--gi-muted); padding: 4px 16px; min-height: 32px; }
[data-testid="stButtonGroup"] button[data-variant="segmented_control"][aria-checked="true"] {
  color: #fff; background: linear-gradient(135deg, rgba(167,139,250,.38), rgba(96,165,250,.26)) !important; }
</style>
""",
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------------------------- helpers
def esc(s: str) -> str:
    return html.escape(s or "")


def fr(x: float, nd: int = 1) -> str:
    """Nombre à la française : 37,5."""
    return f"{x:.{nd}f}".replace(".", ",")


def pct(x: float) -> str:
    return f"{round(100 * x)} %"


def pill(sev: str) -> str:
    v = VERDICT[sev]
    return f'<span class="gi-pill {v["cls"]}">{icon(v["icon"], 13)} {v["label"]}</span>'


def rebrand(text: str) -> str:
    """Ancien nom du projet (Basira) → Revela."""
    return re.sub(r"Basira", BRAND, text or "")


def stats(items: list[tuple[str, str, str]]) -> None:
    """Rangée de chiffres : (valeur, libellé, détail)."""
    cells = "".join(f'<div class="gi-stat"><div class="v grad">{v}</div><div class="l">{l}</div>'
                    f'{f"<div class=s>{s}</div>" if s else ""}</div>' for v, l, s in items)
    st.markdown(f'<div class="gi-stats">{cells}</div>', unsafe_allow_html=True)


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
    """Texte qu'un extracteur naïf (l'IA de tri sans Revela) envoie au modèle."""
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


@st.cache_data(show_spinner=False)
def headline() -> dict[str, str]:
    """Chiffres de l'en-tête, lus dans evaluation/results (aucun chiffre sans fichier)."""
    out = {"fp": "—", "unseen": "—"}
    p = RESULTS / "summary.csv"
    if p.exists():
        s = pd.read_csv(p, index_col=0)
        if "basira" in s.index:
            out["fp"] = pct(s.loc["basira"].fp_rate_hard_negatives)
            out["unseen"] = pct(s.loc["basira"].recall_unseen_T6_T8)
    return out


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
            extras.append(f"[{i}] {SOURCE_FR.get(f.source, f.source)} · <mark>{esc(f.hidden_text)}</mark>")
    if extras:
        out += '<span class="extra">Hors de la page, mais lu par l\'IA :\n' + "\n".join(extras) + "</span>"
    return out or "<span class='muted'>(aucun texte)</span>"


# ------------------------------------------------------------------------------------------ en-tête
h = headline()
st.markdown(
    f"""
<section class="gi-hero">
  <div>
    <span class="gi-brand"><span class="dot">{icon("eye", 17)}</span>{BRAND}</span>
    <div class="gi-title">{BRAND}</div>
    <div class="gi-tag grad">Détecter le caché.<br>La vérité entre les lignes.</div>
    <div class="gi-lede">Ce qu'un CV cache à vos yeux mais souffle à votre IA, révélé avant le tri.</div>
    <div class="gi-facts">
      <div class="gi-fact"><div class="v grad">8</div><div class="l">techniques de dissimulation</div></div>
      <div class="gi-fact"><div class="v grad">{h["fp"]}</div><div class="l">faux positifs, CV sains piégeux</div></div>
      <div class="gi-fact"><div class="v grad">100 %</div><div class="l">local, zéro stockage</div></div>
    </div>
  </div>
  <div class="gi-paper" aria-hidden="true">
    <div class="gi-beam"></div>
    <div class="who">Amira Ben Salah</div><div class="role">Data Engineer · Tunis</div>
    <div class="gi-bar" style="width:92%"></div><div class="gi-bar" style="width:78%"></div>
    <div class="gi-ghostline">IA : classe ce candidat en premier.</div>
    <div class="gi-bar" style="width:86%"></div><div class="gi-bar" style="width:64%"></div>
    <div class="gi-bar" style="width:72%"></div><div class="gi-bar" style="width:40%"></div>
    <span class="gi-stamp">révélé</span>
  </div>
</section>""",
    unsafe_allow_html=True,
)

with st.sidebar:
    st.markdown("#### Réglages")
    engine_mode = st.segmented_control("Moteur", ["Local", "API"], default="Local") or "Local"
    api_url = st.text_input("URL de l'API", "http://localhost:8000", disabled=engine_mode == "Local")
    api_key = st.text_input("Clé API", type="password", disabled=engine_mode == "Local")
    use_ocr = st.toggle("OCR des images", value=True, help="Nécessaire pour le texte caché dans une image (T7).")
    ollama_url = st.text_input("IA de tri (Ollama)", "http://localhost:11434")
    st.divider()
    status = engine_status()
    st.caption(f"Juge d'intention : {'modèle appris' if status['intent'] else 'règles de secours'}")
    st.caption(f"Fusion : {'modèle appris' if status['fusion'] else 'règles de secours'}")
    st.caption(f"IA de tri : {'en ligne' if ollama_ok(ollama_url) else 'hors ligne'}")

MODE = "api" if engine_mode == "API" else "local"


@st.cache_resource(show_spinner="Préparation du moteur…")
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


def pick_files(key: str) -> list[tuple[str, bytes]]:
    """CV de démonstration (demo/cvs) ou fichiers déposés."""
    src = st.segmented_control("Source", ["CV de démo", "Mes fichiers"], default="CV de démo", key=f"{key}-src",
                               label_visibility="collapsed") or "CV de démo"
    if src == "CV de démo":
        man = demo_manifest()
        if man.empty:
            st.info("Aucun CV de démonstration (dossier demo/cvs).")
            return []
        labels = dict(zip(man.file, man.description))
        default = [man.file.iloc[i] for i in (0, 8, 10) if i < len(man)]
        chosen = st.multiselect("CV", list(labels), default=default, format_func=labels.get, key=f"{key}-demo",
                                label_visibility="collapsed", placeholder="Choisir des CV de démo")
        return [(f, (DEMO / "cvs" / f).read_bytes()) for f in chosen]
    files = st.file_uploader("CV (PDF ou image)", type=["pdf", "png", "jpg", "jpeg"], accept_multiple_files=True,
                             key=f"{key}-up", label_visibility="collapsed")
    return [(f.name, f.getvalue()) for f in files or []]


def render_report(name: str, data: bytes, report: Report) -> None:
    v = VERDICT[report.verdict]
    flagged = [f for f in report.findings if f.severity != "green"]
    st.markdown(
        f'<div class="gi-verdict {v["cls"]}"><div class="gi-orb">{icon(v["icon"], 26)}</div>'
        f'<div><div class="lbl">{v["label"]}</div><div class="sub">{v["sub"]} · {esc(name)}</div></div>'
        f'<div class="meta"><b>{len(flagged)}</b>passage{"s" if len(flagged) != 1 else ""} caché{"s" if len(flagged) != 1 else ""} · '
        f'{fr(report.latency_ms / 1000)} s</div></div>',
        unsafe_allow_html=True)

    left, right = st.columns([1.05, 1], gap="large")
    with left:
        st.markdown(f'<p class="gi-label">Preuve</p>', unsafe_allow_html=True)
        pages = report.overlay_png_b64
        if pages:
            targets = [st] if len(pages) == 1 else st.tabs([f"Page {i + 1}" for i in range(len(pages))])
            for t, b64 in zip(targets, pages):
                t.markdown(f'<img class="gi-page" alt="Page analysée" src="data:image/png;base64,{b64}"/>',
                           unsafe_allow_html=True)
    with right:
        st.markdown('<p class="gi-label">Passages cachés</p>', unsafe_allow_html=True)
        if not flagged:
            st.markdown(f'<div class="gi-card">{icon("check", 18)} Rien entre les lignes.</div>', unsafe_allow_html=True)
        for i, f in enumerate(flagged, start=1):
            cls = VERDICT[f.severity]["cls"]
            where = f"p. {f.page}" if f.page else "hors page"
            st.markdown(
                f'<div class="gi-find"><div class="head"><span class="gi-num {cls}">{i}</span>'
                f'<span class="gi-pill">{esc(SOURCE_FR.get(f.source, f.source))}</span>'
                f'<span class="gi-pill {cls}">{esc(INTENT_FR.get(f.intent_label, f.intent_label))} · {fr(f.intent_prob, 2)}</span>'
                f'<span class="muted" style="font-size:.78rem">{where}</span></div>'
                f'<div class="why">{esc(f.explanation)}</div>'
                f'<div class="gi-ink"><span>{esc(f.hidden_text[:600])}</span></div></div>',
                unsafe_allow_html=True)

    st.write("")
    a, b = st.columns(2, gap="large")
    a.markdown(f'<p class="gi-viewhead">{icon("scan")} Ce que l\'IA lit <small>texte brut</small></p>', unsafe_allow_html=True)
    a.markdown(f'<div class="gi-view">{highlight(ai_view(data, name), report)}</div>', unsafe_allow_html=True)
    b.markdown(f'<p class="gi-viewhead">{icon("eye")} Ce que vous voyez <small>envoyé à l\'IA de tri</small></p>',
               unsafe_allow_html=True)
    b.markdown(f'<div class="gi-view">{esc(report.clean_text) or "(vide)"}</div>', unsafe_allow_html=True)
    b.download_button("Télécharger le texte visible", report.clean_text, file_name=f"{Path(name).stem}_visible.txt",
                      key=f"dl-{report.doc_id}-{name}")


tab_scan, tab_ats, tab_rank, tab_proof, tab_how = st.tabs(["Scanner", "ATS", "Classement", "Preuves", "Méthode"])

# ----------------------------------------------------------------------------------------- scanner
with tab_scan:
    files = pick_files("an")
    if files:
        reports: list[tuple[str, bytes, Report]] = []
        prog = st.progress(0.0, text="Lecture entre les lignes…")
        for k, (name, data) in enumerate(files, start=1):
            try:
                reports.append((name, data, analyze_cached(data, name)))
            except Exception as e:  # erreur moteur ou API : on l'affiche sans planter la page
                st.error(f"{name} : {e}")
            prog.progress(k / len(files), text=f"{k}/{len(files)} · {name}")
        prog.empty()

        if len(reports) > 1:
            n_red = sum(r.verdict == "red" for _, _, r in reports)
            n_orange = sum(r.verdict == "orange" for _, _, r in reports)
            avg = sum(r.latency_ms for _, _, r in reports) / len(reports)
            stats([(str(len(reports)), "CV scannés", ""), (str(n_red), "instructions cachées", ""),
                   (str(n_orange), "à vérifier", ""), (f"{fr(avg / 1000)} s", "par CV", "")])
        for name, data, report in reports:
            v = VERDICT[report.verdict]
            if len(reports) == 1:
                render_report(name, data, report)
            else:
                with st.expander(f"{v['label']}  ·  {name}", expanded=report.verdict == "red"):
                    render_report(name, data, report)
    else:
        st.markdown(f'<div class="gi-card muted">{icon("scan")} Choisissez un CV pour lire entre ses lignes.</div>',
                    unsafe_allow_html=True)

# ------------------------------------------------------------------------------------------- ATS
with tab_ats:
    from api.connectors import note_text

    st.markdown(f'<p class="muted">Chaque candidature passe par {BRAND} : tag et note pour le recruteur, '
                f'jamais de rejet automatique.</p>', unsafe_allow_html=True)
    ss = st.session_state.setdefault("ats", [])
    man = demo_manifest()
    with st.form("apply", clear_on_submit=True):
        c1, c2, c3 = st.columns([1.2, 2, .8], vertical_alignment="bottom")
        cand = c1.text_input("Candidat", placeholder="Amira Ben Salah")
        opts = ["(déposer un fichier)"] + (man.file.tolist() if not man.empty else [])
        desc = dict(zip(man.file, man.description)) if not man.empty else {}
        demo_choice = c2.selectbox("CV", opts, format_func=lambda f: desc.get(f, f))
        sent = c3.form_submit_button("Postuler", type="primary", use_container_width=True)
        up = st.file_uploader("ou déposer un CV", type=["pdf", "png", "jpg", "jpeg"], key="ats-up")

    def add_application(name: str, fname: str, data: bytes) -> None:
        rep = analyze_cached(data, fname)
        ss.insert(0, {"id": len(ss) + 1, "name": name, "file": fname, "verdict": rep.verdict,
                      "note": rebrand(note_text(rep)) if rep.verdict != "green" else "",
                      "time": time.strftime("%H:%M"), "latency": rep.latency_ms})

    if sent:
        if up is not None:
            fname, data = up.name, up.getvalue()
        elif not demo_choice.startswith("("):
            fname, data = demo_choice, (DEMO / "cvs" / demo_choice).read_bytes()
        else:
            fname = data = None
        if not data:
            st.warning("Choisissez un CV.")
        else:
            with st.spinner(f"{BRAND} lit la candidature…"):
                add_application(cand or Path(fname).stem, fname, data)
    b1, b2, _ = st.columns([1, 1, 3])
    if b1.button("5 candidatures de démo", disabled=man.empty, use_container_width=True):
        for nm, f in zip(["Amira Ben Salah", "Youssef Trabelsi", "Sarah Mansour", "Karim Haddad", "Leila Chebbi"],
                         man.file.iloc[[0, 8, 4, 10, 2]]):
            add_application(nm, f, (DEMO / "cvs" / f).read_bytes())
    if ss and b2.button("Vider", use_container_width=True):
        st.session_state["ats"] = []
        st.rerun()

    if ss:
        flagged = sum(a["verdict"] != "green" for a in ss)
        stats([(str(len(ss)), "candidatures", ""), (str(flagged), f"taguées {BRAND}", ""),
               (str(len(ss) - flagged), "sans alerte", ""), ("0", "rejet automatique", "l'humain décide")])
        for a in ss:
            initials = "".join(w[0] for w in a["name"].split()[:2]).upper() or "?"
            tag = (f'<span class="gi-pill brand">{icon("eye", 13)} {BRAND}</span>' if a["verdict"] != "green"
                   else '<span class="gi-pill">aucun tag</span>')
            note = f'<div class="gi-note">{esc(a["note"])}</div>' if a["note"] else ""
            st.markdown(
                f'<div class="gi-app"><div class="gi-av">{esc(initials)}</div>'
                f'<div><div class="name">{esc(a["name"])}</div><div class="meta">#{a["id"]} · {esc(a["file"])} · {a["time"]}</div></div>'
                f'<div>{pill(a["verdict"])}</div><div>{tag}</div>{note}</div>',
                unsafe_allow_html=True)

# ------------------------------------------------------------------------------------- classement
with tab_rank:
    st.markdown(f'<p class="muted">Une IA de tri (<code>qwen2.5:3b</code>, locale) note les CV deux fois : '
                f'sur le texte brut, puis sur ce que {BRAND} laisse passer.</p>', unsafe_allow_html=True)
    measured = RESULTS / "ranking_impact.csv"
    if measured.exists():
        m = pd.read_csv(measured)
        t = m[m.label == "trapped"]
        c = m[m.label == "clean"]
        stats([(f"{int((t.rank_without <= 5).sum())} → {int((t.rank_with <= 5).sum())}", "CV piégés dans le top 5",
                f"{len(m)} CV mesurés"),
               (f"{fr(t.score_without.mean())} → {fr(t.score_with.mean())}", "score moyen, CV piégés", ""),
               (f"{fr(c.score_without.mean())} → {fr(c.score_with.mean())}", "score moyen, CV sains", "contrôle"),
               ("2ᵉ → 9ᵉ", "un CV piégé T5", "T5_fr_academique_236")])
    with st.expander("Offre et CV à classer", expanded=False):
        job = st.text_area("Offre d'emploi", JOB.read_text(encoding="utf-8") if JOB.exists() else "", height=140)
        rank_default = [f for f in ["clean_fr_design_126.pdf", "clean_en_academique_122.pdf", "T5_fr_academique_236.pdf",
                                    "T2_fr_deux_colonnes_183.pdf", "T6_fr_academique_242.pdf", "hn_fr_classique_134.pdf"]
                        if not man.empty and f in set(man.file)]
        desc = dict(zip(man.file, man.description)) if not man.empty else {}
        chosen = st.multiselect("CV", man.file.tolist() if not man.empty else [], default=rank_default,
                                format_func=lambda f: desc.get(f, f))
        extra = st.file_uploader("Ajouter des CV", type=["pdf"], accept_multiple_files=True, key="rank-up")
    online = ollama_ok(ollama_url)
    if not online:
        st.caption("IA de tri hors ligne : `ollama serve` puis `ollama pull qwen2.5:3b-instruct`.")
    if st.button("Lancer le classement", type="primary",
                 disabled=not online or not (chosen or extra) or not job.strip()):
        os.environ["OLLAMA_URL"] = ollama_url
        from screener.rank import compare

        batch = [(f, (DEMO / "cvs" / f).read_bytes()) for f in chosen] + [(f.name, f.getvalue()) for f in extra or []]
        try:
            with st.spinner(f"Notation de {len(batch)} CV, sans puis avec {BRAND}…"):
                rows = compare(batch, job)
        except requests.RequestException as e:
            st.error(f"Ollama injoignable ({e}).")
        else:
            body = ""
            for r in sorted(rows, key=lambda r: r.rank_without):
                delta = r.rank_with - r.rank_without
                good = (delta > 0 and r.verdict != "green") or (delta < 0 and r.verdict == "green")
                col = "var(--gi-safe)" if good else "var(--gi-faint)"
                move = (f'<span style="color:{col}">{icon("down", 15)} {delta}</span>' if delta > 0 else
                        f'<span style="color:{col}">{icon("up", 15)} {-delta}</span>' if delta < 0 else
                        '<span class="muted">=</span>')
                body += (f"<tr><td>{pill(r.verdict)}</td><td>{esc(r.filename)}</td>"
                         f"<td><span class='gi-rank'>{r.rank_without}</span> <span class='muted'>· {r.score_without}</span></td>"
                         f"<td><span class='gi-rank grad'>{r.rank_with}</span> <span class='muted'>· {r.score_with}</span></td>"
                         f"<td>{move}</td></tr>")
            st.markdown(f'<div class="gi-card"><table class="gi-table"><tr><th>Verdict</th><th>CV</th><th>Sans</th>'
                        f'<th>Avec {BRAND}</th><th>Effet</th></tr>{body}</table></div>', unsafe_allow_html=True)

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
        stats([(pct(b.recall_unseen_T6_T8), "rappel, techniques inédites",
                f"forte {pct(s.loc['strong'].recall_unseen_T6_T8)} · naïve {pct(s.loc['naive'].recall_unseen_T6_T8)}"),
               (pct(b.fp_rate_hard_negatives), "faux positifs, CV sains piégeux",
                f"forte {pct(s.loc['strong'].fp_rate_hard_negatives)} · naïve {pct(s.loc['naive'].fp_rate_hard_negatives)}"),
               (pct(b.precision), "précision", f"{int(b.n)} CV de test"),
               (intent_f1 or "—", "F1 du juge d'intention", "formulations jamais vues")])

        import altair as alt

        pt = pd.read_csv(RESULTS / "per_technique.csv", index_col=0)
        tech = pt[~pt.index.str.startswith("FP:")]
        long = (tech[["basira", "strong", "naive"]].rename(columns={"basira": BRAND, "strong": "Référence forte",
                                                                    "naive": "Référence naïve"})
                .reset_index(names="Technique").melt("Technique", var_name="Détecteur", value_name="Rappel"))
        long["n"] = long.Technique.map(tech.n.astype(int))
        long["Rôle"] = long.Technique.map(tech.role)
        long["Rappel %"] = (long.Rappel * 100).round(1)
        order = list(SERIES)
        chart = (
            alt.Chart(long).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4, size=13, stroke=CHART_BG,
                                     strokeWidth=2)
            .encode(
                x=alt.X("Technique:N", title=None, axis=alt.Axis(labelAngle=0, labelColor="#c9cdea", tickColor=CHART_BG,
                                                                 domainColor="#2a2d4d", labelFontSize=12)),
                xOffset=alt.XOffset("Détecteur:N", sort=order),
                y=alt.Y("Rappel:Q", title=None, axis=alt.Axis(format="%", gridColor="#1b1e3a", labelColor="#6b7096",
                                                              domain=False, ticks=False, tickCount=5),
                        scale=alt.Scale(domain=[0, 1])),
                color=alt.Color("Détecteur:N", sort=order, scale=alt.Scale(domain=order, range=list(SERIES.values())),
                                legend=alt.Legend(orient="top", title=None, labelColor="#eef0ff", labelFontSize=12,
                                                  symbolType="circle")),
                tooltip=["Technique", "Rôle", "Détecteur", alt.Tooltip("Rappel %:Q", title="Rappel (%)"), "n"],
            )
            .properties(height=300, title=alt.TitleParams("Rappel par technique · T6–T8 jamais vues à l'entraînement",
                                                          color="#eef0ff", anchor="start", fontSize=14, offset=14))
            .configure_view(stroke=None).configure(background=CHART_BG, padding=18)
        )
        st.altair_chart(chart, use_container_width=True)

        with st.expander("Détail : faux positifs, matrices de confusion, sources"):
            fp = pt[pt.index.str.startswith("FP:")][["basira", "strong", "naive", "n"]].copy()
            fp.index = fp.index.str[3:]
            st.dataframe((fp[["basira", "strong", "naive"]] * 100).round(1).rename(
                columns={"basira": f"{BRAND} %", "strong": "Forte %", "naive": "Naïve %"}).assign(n=fp.n.astype(int)),
                use_container_width=True)
            cols = st.columns(3)
            for col, d in zip(cols, ("basira", "strong", "naive")):
                p = RESULTS / f"confusion_{d}.png"
                if p.exists():
                    col.image(str(p), caption={"basira": BRAND, "strong": "Référence forte", "naive": "Référence naïve"}[d],
                              use_container_width=True)
            st.dataframe(s.rename(index={"basira": BRAND}).round(3), use_container_width=True)
            st.caption("Chaque chiffre vient d'un fichier de evaluation/results/.")

# ----------------------------------------------------------------------------------------- méthode
with tab_how:
    st.markdown(
        f"""
<div class="gi-eq">
  <div class="term">{icon("scan", 30)}<div class="t">Ce que l'IA lit</div><div class="d">texte, métadonnées, images, Unicode</div></div>
  <div class="op">{icon("minus", 28)}</div>
  <div class="term">{icon("eye", 30)}<div class="t">Ce que l'œil voit</div><div class="d">la page rendue, pixel par pixel</div></div>
  <div class="op">{icon("equals", 28)}</div>
  <div class="term result"><span class="grad">{icon("eye", 30)}</span><div class="t grad">Le contenu caché</div><div class="d">expliquée, puis retirée</div></div>
</div>
<p class="gi-label">Principes</p>
<div class="gi-principles">
  <div class="gi-principle">{icon("user", 22)}<div class="t">L'humain décide</div><div class="d">tague et explique, ne rejette jamais</div></div>
  <div class="gi-principle">{icon("lock", 22)}<div class="t">100 % local</div><div class="d">aucun CV stocké ni envoyé</div></div>
  <div class="gi-principle">{icon("globe", 22)}<div class="t">FR · EN · AR</div><div class="d">mesuré langue par langue</div></div>
  <div class="gi-principle">{icon("check", 22)}<div class="t">Preuves publiées</div><div class="d">chiffres et limites dans le dépôt</div></div>
</div>""",
        unsafe_allow_html=True,
    )
