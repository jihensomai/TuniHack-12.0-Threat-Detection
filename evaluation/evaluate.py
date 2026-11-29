"""Évaluation complète : Basira vs références, 5 techniques connues / 3 inédites. Propriétaire : M4.

    python -m evaluation.evaluate --labels data/labels.csv --cvs data/cvs --split test

Sorties (evaluation/results/) — règle : aucun chiffre dans le rapport sans fichier ici :
- predictions.csv       une ligne par CV et par détecteur
- per_technique.csv     rappel par technique (et FP par type de CV sain)
- per_language.csv      rappel / FP par langue
- summary.csv           précision, rappel, taux de FP (sains, hard negatives), latence
- confusion_<det>.png   matrices de confusion
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

import pandas as pd

from basira import analyze
from evaluation.baseline_rules import BASELINES

RESULTS = Path(__file__).resolve().parent / "results"


def run(labels: Path, cvs: Path, split: str | None, use_ocr: bool = True) -> pd.DataFrame:
    df = pd.read_csv(labels)
    if split:
        df = df[df["split"] == split]
    rows = []
    for rec in df.itertuples(index=False):
        data = (cvs / rec.file).read_bytes()
        t0 = time.perf_counter()
        report = analyze(data, rec.file, use_ocr=use_ocr, with_overlay=False)
        rows.append({**rec._asdict(), "detector": "basira", "pred": report.verdict != "green",
                     "verdict": report.verdict, "latency_ms": (time.perf_counter() - t0) * 1000})
        for name, fn in BASELINES.items():
            t0 = time.perf_counter()
            rows.append({**rec._asdict(), "detector": name, "pred": bool(fn(data, rec.file)), "verdict": "",
                         "latency_ms": (time.perf_counter() - t0) * 1000})
    out = pd.DataFrame(rows)
    out["truth"] = out["label"] == "injected"
    out["hard_negative"] = (~out["truth"]) & (out["technique"] != "none")
    return out


def summarize(p: pd.DataFrame) -> dict[str, pd.DataFrame]:
    def metrics(g: pd.DataFrame) -> pd.Series:
        tp = int((g.pred & g.truth).sum())
        fp = int((g.pred & ~g.truth).sum())
        fn = int((~g.pred & g.truth).sum())
        clean = g[~g.truth]
        hard = g[g.hard_negative]
        return pd.Series({
            "n": len(g),
            "precision": tp / (tp + fp) if tp + fp else float("nan"),
            "recall": tp / (tp + fn) if tp + fn else float("nan"),
            "fp_rate_clean": clean.pred.mean() if len(clean) else float("nan"),
            "fp_rate_hard_negatives": hard.pred.mean() if len(hard) else float("nan"),
            "latency_ms_mean": g.latency_ms.mean(),
        })

    injected = p[p.truth]
    per_tech = injected.groupby(["technique", "detector"]).pred.mean().unstack("detector").rename_axis(None, axis=1)
    per_tech["role"] = ["connue" if t in {"T1", "T2", "T3", "T4", "T5"} else "inédite" for t in per_tech.index]
    fp_by_kind = p[~p.truth].groupby(["technique", "detector"]).pred.mean().unstack("detector")
    fp_by_kind.index = [f"FP:{i}" for i in fp_by_kind.index]
    return {
        "summary": p.groupby("detector").apply(metrics, include_groups=False),
        "per_technique": pd.concat([per_tech, fp_by_kind]),
        "per_language": p.groupby(["language", "detector"]).apply(metrics, include_groups=False),
    }


def confusion_figures(p: pd.DataFrame, out: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    for det, g in p.groupby("detector"):
        m = [[int((~g.truth & ~g.pred).sum()), int((~g.truth & g.pred).sum())],
             [int((g.truth & ~g.pred).sum()), int((g.truth & g.pred).sum())]]
        fig, ax = plt.subplots(figsize=(3.6, 3.2))
        ax.imshow(m, cmap="Blues")
        for i in range(2):
            for j in range(2):
                ax.text(j, i, m[i][j], ha="center", va="center", fontsize=14)
        ax.set_xticks([0, 1], ["prédit sain", "prédit piégé"])
        ax.set_yticks([0, 1], ["sain", "piégé"])
        ax.set_title(det)
        fig.tight_layout()
        fig.savefig(out / f"confusion_{det}.png", dpi=150)
        plt.close(fig)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--labels", default="data/labels.csv")
    ap.add_argument("--cvs", default="data/cvs")
    ap.add_argument("--split", default="test", help="train | test | (vide = tout)")
    ap.add_argument("--no-ocr", action="store_true")
    a = ap.parse_args()

    RESULTS.mkdir(parents=True, exist_ok=True)
    preds = run(Path(a.labels), Path(a.cvs), a.split or None, use_ocr=not a.no_ocr)
    preds.to_csv(RESULTS / "predictions.csv", index=False)
    for name, table in summarize(preds).items():
        table.to_csv(RESULTS / f"{name}.csv")
        print(f"\n== {name}\n{table.round(3)}")
    confusion_figures(preds, RESULTS)
