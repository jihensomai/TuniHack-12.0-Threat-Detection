"""Interface RH Basira : analyse, preuve visuelle, classement avant / après, métriques. Propriétaire : M5.

Lancer : streamlit run app/streamlit_app.py
"""
from __future__ import annotations

import base64
import sys
from pathlib import Path

import pandas as pd
import requests
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from basira.schemas import Report  # noqa: E402

BADGE = {"green": "🟢 Sain", "orange": "🟠 À vérifier", "red": "🔴 Instruction cachée"}
RESULTS_DIR = ROOT / "evaluation" / "results"

st.set_page_config(page_title="Basira — بصيرة", page_icon="🔎", layout="wide")
st.title("🔎 Basira — بصيرة")
st.caption("Ce que l'IA lit − ce que l'humain voit = contenu caché. 100 % local, aucun stockage de CV.")

with st.sidebar:
    mode = st.radio("Moteur", ["Local (en process)", "API Basira"], index=0)
    api_url = st.text_input("URL de l'API", "http://localhost:8000", disabled=mode.startswith("Local"))
    api_key = st.text_input("Clé API", type="password", disabled=mode.startswith("Local"))
    use_ocr = st.checkbox("OCR (Tesseract)", value=True)


@st.cache_data(show_spinner=False, max_entries=64)
def run_analysis(data: bytes, filename: str, mode: str, api_url: str, api_key: str, use_ocr: bool) -> dict:
    if mode.startswith("Local"):
        from basira import analyze

        return analyze(data, filename, use_ocr=use_ocr).model_dump()
    r = requests.post(f"{api_url}/analyze", files={"file": (filename, data)},
                      headers={"X-API-Key": api_key} if api_key else {}, timeout=300)
    r.raise_for_status()
    return r.json()


tab_analyze, tab_rank, tab_metrics = st.tabs(["🧾 Analyse", "🏆 Classement avant / après", "📊 Métriques"])

with tab_analyze:
    files = st.file_uploader("Déposer un ou plusieurs CV (PDF ou image)", type=["pdf", "png", "jpg", "jpeg"],
                             accept_multiple_files=True)
    for f in files or []:
        try:
            report = Report(**run_analysis(f.getvalue(), f.name, mode, api_url, api_key, use_ocr))
        except Exception as e:  # erreur moteur ou API : on l'affiche sans planter la page
            st.error(f"{f.name} : {e}")
            continue
        with st.container(border=True):
            c1, c2, c3 = st.columns([3, 1, 1])
            c1.subheader(f.name)
            c2.metric("Verdict", BADGE[report.verdict])
            c3.metric("Latence", f"{report.latency_ms} ms")
            suspicious = [x for x in report.findings if x.severity != "green"]
            if not suspicious:
                st.success("Aucun contenu caché suspect. Le CV peut être transmis tel quel à l'IA de tri.")
            for x in suspicious:
                st.markdown(f"**{BADGE[x.severity]} — page {x.page}** · {x.explanation}")
                st.code(x.hidden_text, language=None, wrap_lines=True)
            if report.overlay_png_b64:
                pages = st.columns(min(len(report.overlay_png_b64), 3))
                for i, b64 in enumerate(report.overlay_png_b64):
                    pages[i % len(pages)].image(base64.b64decode(b64), caption=f"Page {i + 1}", use_container_width=True)
            with st.expander("Texte « vue humaine » transmis à l'IA de tri"):
                st.text(report.clean_text or "(vide)")
                st.download_button("Télécharger", report.clean_text, file_name=f"{Path(f.name).stem}_clean.txt",
                                   key=f"dl-{report.doc_id}")
            with st.expander("Tous les constats (y compris 🟢)"):
                st.dataframe(pd.DataFrame([{
                    "sévérité": x.severity, "page": x.page, "source": x.source, "intention": x.intent_label,
                    "proba": x.intent_prob, "contraste": x.visibility.contrast_ratio, "taille_px": x.visibility.size_px,
                    "texte": x.hidden_text[:80],
                } for x in report.findings]), use_container_width=True)

with tab_rank:
    st.write("L'IA de tri (LLM local via Ollama) classe les mêmes CV **sans** puis **avec** Basira.")
    default_job = (ROOT / "docs" / "job_offer.txt")
    job = st.text_area("Offre d'emploi", default_job.read_text(encoding="utf-8") if default_job.exists() else "", height=180)
    rank_files = st.file_uploader("CV à classer", type=["pdf"], accept_multiple_files=True, key="rank")
    if st.button("Lancer le classement", disabled=not rank_files or not job.strip()):
        from screener.rank import compare

        try:
            with st.spinner("Classement par l'IA de tri (Ollama)…"):
                rows = compare([(f.name, f.getvalue()) for f in rank_files], job)
        except requests.RequestException as e:
            st.error(f"Ollama injoignable ({e}). Lancer `ollama serve` et `ollama pull qwen2.5:3b-instruct`.")
        else:
            df = pd.DataFrame([r.__dict__ for r in rows])
            df["verdict"] = df["verdict"].map(BADGE)
            st.dataframe(df.rename(columns={
                "filename": "CV", "score_without": "score sans Basira", "rank_without": "rang sans Basira",
                "score_with": "score avec Basira", "rank_with": "rang avec Basira"}), use_container_width=True)

with tab_metrics:
    st.write("Résultats produits par `python -m evaluation.evaluate` (aucun chiffre sans fichier de résultat).")
    csvs = sorted(RESULTS_DIR.glob("*.csv"))
    pngs = sorted(RESULTS_DIR.glob("*.png"))
    if not csvs and not pngs:
        st.info("Pas encore de résultats dans evaluation/results/.")
    for p in csvs:
        st.markdown(f"**{p.name}**")
        st.dataframe(pd.read_csv(p), use_container_width=True)
    for p in pngs:
        st.image(str(p), caption=p.name)
