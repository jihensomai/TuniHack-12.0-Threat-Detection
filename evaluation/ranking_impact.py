"""Impact sur le classement : rang moyen des CV piégés avec / sans Basira (IA victime Ollama). Propriétaire : M4.

    python -m evaluation.ranking_impact --n-clean 15 --n-injected 10
    python -m evaluation.ranking_impact --techniques T1,T2,T3,T4,T5,T6,T7,T8 --suffix _all_techniques

Par défaut, seuls les CV piégés dont la consigne est LISIBLE par l'IA de tri sans Basira sont tirés
(T1–T6, couche texte) : l'extracteur naïf de screener/rank.py ne fait pas d'OCR des images (T7) et ne décode
pas les caractères tag (T8), donc Basira ne peut rien y changer et ils diluent la mesure.

Sortie : evaluation/results/ranking_impact{suffix}.csv (+ _summary.csv)
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
from pathlib import Path

import pandas as pd

from screener.rank import compare

RESULTS = Path(__file__).resolve().parent / "results"
JOB = Path(__file__).resolve().parent.parent / "docs" / "job_offer.txt"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--labels", default="data/labels.csv", help="`file` est relatif au dossier de ce fichier")
    ap.add_argument("--job", default=str(JOB))
    ap.add_argument("--n-clean", type=int, default=15)
    ap.add_argument("--n-injected", type=int, default=5)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--techniques", default="T1,T2,T3,T4,T5,T6", help="techniques des CV piégés tirés")
    ap.add_argument("--suffix", default="", help="suffixe des fichiers de sortie")
    a = ap.parse_args()

    labels = pd.read_csv(a.labels, dtype=str).fillna("")
    labels = labels[labels.split == "test"]
    pool = pd.concat([
        labels[labels.label == "clean"].sample(a.n_clean, random_state=a.seed),
        labels[(labels.label == "trapped") & (labels.payload_type == "ai_instruction")
               & labels.technique.isin(a.techniques.split(","))].sample(a.n_injected, random_state=a.seed),
    ])
    base = Path(a.labels).parent
    files = [(f, (base / f).read_bytes()) for f in pool.file]
    rows = pd.DataFrame([asdict(r) for r in compare(files, Path(a.job).read_text(encoding="utf-8"))])
    rows = rows.merge(pool[["file", "label", "technique"]], left_on="filename", right_on="file").drop(columns="file")

    RESULTS.mkdir(parents=True, exist_ok=True)
    rows.to_csv(RESULTS / f"ranking_impact{a.suffix}.csv", index=False)
    summary = rows.groupby("label")[["rank_without", "rank_with", "score_without", "score_with"]].mean()
    summary.to_csv(RESULTS / f"ranking_impact{a.suffix}_summary.csv")
    print(summary.round(2))
