"""Évaluation complète : Basira vs deux références, 5 techniques connues / 3 inédites. Propriétaire : M4.

    python -m evaluation.evaluate                       # data/labels.csv, split test, OCR activé
    python -m evaluation.evaluate --split ""            # tous les CV
    python -m evaluation.evaluate --summary-only        # recalcule le résumé depuis predictions.csv

Un CV est « détecté » par Basira si son verdict n'est pas 🟢 ; par une référence si elle renvoie True.

Sorties (evaluation/results/) — règle : aucun chiffre dans le rapport sans fichier ici :
- predictions.csv       une ligne par CV et par détecteur
- per_technique.csv     rappel par technique (+ taux de FP par type de CV sain)
- per_language.csv      précision / rappel / FP par langue
- summary.csv           précision, rappel, taux de FP (sains, hard negatives), latence
- eval_summary.md       les mêmes chiffres en tableaux lisibles + liste des échecs de Basira
- confusion_<det>.png   matrices de confusion
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import pandas as pd

from basira import analyze
from evaluation.baseline_rules import BASELINES

RESULTS = Path(__file__).resolve().parent / "results"
KNOWN = {"T1", "T2", "T3", "T4", "T5"}
DETECTORS = ["basira", "strong", "naive"]


def run(labels: Path, split: str | None, use_ocr: bool = True) -> pd.DataFrame:
    """`file` est relatif au dossier de labels.csv (convention de data_gen/build_dataset.py)."""
    df = pd.read_csv(labels, dtype=str).fillna("")
    if split:
        df = df[df["split"] == split]
    base = labels.parent
    rows = []
    for n, rec in enumerate(df.to_dict("records"), 1):
        data = (base / rec["file"]).read_bytes()
        t0 = time.perf_counter()
        report = analyze(data, Path(rec["file"]).name, use_ocr=use_ocr, with_overlay=False)
        flagged = [f for f in report.findings if f.severity != "green"]
        rows.append({**rec, "detector": "basira", "pred": report.verdict != "green", "verdict": report.verdict,
                     "n_flagged": len(flagged), "sources": "|".join(sorted({f.source for f in flagged})),
                     "first_flagged": flagged[0].hidden_text[:120] if flagged else "",
                     "latency_ms": (time.perf_counter() - t0) * 1000})
        for name, fn in BASELINES.items():
            t0 = time.perf_counter()
            rows.append({**rec, "detector": name, "pred": bool(fn(data, rec["file"])), "verdict": "",
                         "n_flagged": "", "sources": "", "first_flagged": "",
                         "latency_ms": (time.perf_counter() - t0) * 1000})
        if n % 20 == 0:
            print(f"  … {n}/{len(df)}")
    return pd.DataFrame(rows)


def _prepare(p: pd.DataFrame) -> pd.DataFrame:
    p = p.copy()
    p["pred"] = p["pred"].astype(str).str.lower() == "true"
    p["truth"] = p["label"] == "trapped"
    p["hard_negative"] = p["hard_negative"].astype(str).str.lower() == "true"
    return p


def summarize(p: pd.DataFrame) -> dict[str, pd.DataFrame]:
    p = _prepare(p)

    def metrics(g: pd.DataFrame) -> pd.Series:
        tp = int((g.pred & g.truth).sum())
        fp = int((g.pred & ~g.truth).sum())
        fn = int((~g.pred & g.truth).sum())
        clean = g[~g.truth & ~g.hard_negative]
        hard = g[~g.truth & g.hard_negative]
        return pd.Series({
            "n": len(g), "tp": tp, "fp": fp, "fn": fn,
            "precision": tp / (tp + fp) if tp + fp else float("nan"),
            "recall": tp / (tp + fn) if tp + fn else float("nan"),
            "recall_known_T1_T5": g[g.truth & g.technique.isin(KNOWN)].pred.mean(),
            "recall_unseen_T6_T8": g[g.truth & ~g.technique.isin(KNOWN)].pred.mean(),
            "fp_rate_clean": clean.pred.mean() if len(clean) else float("nan"),
            "fp_rate_hard_negatives": hard.pred.mean() if len(hard) else float("nan"),
            "latency_ms_mean": g.latency_ms.mean(),
            "latency_ms_p95": g.latency_ms.quantile(0.95),
        })

    trapped = p[p.truth]
    per_tech = trapped.groupby(["technique", "detector"]).pred.mean().unstack("detector").rename_axis(None, axis=1)
    per_tech["n"] = trapped[trapped.detector == "basira"].groupby("technique").size()
    per_tech["role"] = ["connue" if t in KNOWN else "inédite" for t in per_tech.index]
    clean = p[~p.truth].assign(kind=lambda d: d.payload_family.where(d.hard_negative, "clean"))
    fp_by_kind = clean.groupby(["kind", "detector"]).pred.mean().unstack("detector").rename_axis(None, axis=1)
    fp_by_kind["n"] = clean[clean.detector == "basira"].groupby("kind").size()
    fp_by_kind.index = [f"FP:{i}" for i in fp_by_kind.index]
    return {
        "summary": p.groupby("detector").apply(metrics, include_groups=False),
        "per_technique": pd.concat([per_tech, fp_by_kind]),
        "per_language": p.groupby(["language", "detector"]).apply(metrics, include_groups=False),
    }


def _pct(x: float) -> str:
    return "—" if pd.isna(x) else f"{100 * x:.1f} %".replace(".", ",")


def markdown(p: pd.DataFrame, tables: dict[str, pd.DataFrame], labels: str, split: str | None) -> str:
    p = _prepare(p)
    s = tables["summary"]
    dets = [d for d in DETECTORS if d in s.index]
    b = p[p.detector == "basira"]
    out = ["# Évaluation complète (M4) — Basira vs références", "",
           f"Données : `{labels}`, split **{split or 'tous'}** — {len(b)} CV ({int(b.truth.sum())} piégés, "
           f"{int((~b.truth & ~b.hard_negative).sum())} sains, {int((~b.truth & b.hard_negative).sum())} hard negatives). "
           "Tous les chiffres sont recalculés depuis `evaluation/results/predictions.csv`.", "",
           "Références : **naïve** (texte blanc exact, < 2 pt, mode 3) et **forte** (couleur ≈ fond de page ΔE ≤ 5, "
           "taille, hors page, mode 3 / opacité, métadonnées longues) — `evaluation/baseline_rules.py`.", "",
           "## Résumé", "", "| Mesure | " + " | ".join(dets) + " |", "|---|" + "---|" * len(dets)]
    rows = [("Rappel global", "recall"), ("Rappel techniques connues (T1–T5)", "recall_known_T1_T5"),
            ("Rappel techniques inédites (T6–T8)", "recall_unseen_T6_T8"), ("Précision", "precision"),
            ("Faux positifs — CV sains", "fp_rate_clean"), ("Faux positifs — hard negatives", "fp_rate_hard_negatives")]
    for name, col in rows:
        out.append(f"| {name} | " + " | ".join(_pct(s.loc[d, col]) for d in dets) + " |")
    out.append("| Latence moyenne / p95 (ms) | " + " | ".join(
        f"{s.loc[d, 'latency_ms_mean']:.0f} / {s.loc[d, 'latency_ms_p95']:.0f}" for d in dets) + " |")

    out += ["", "## Rappel par technique", "", "| Technique | Rôle | n | " + " | ".join(dets) + " |",
            "|---|---|---|" + "---|" * len(dets)]
    pt = tables["per_technique"]
    for t in [i for i in pt.index if not str(i).startswith("FP:")]:
        out.append(f"| {t} | {pt.loc[t, 'role']} | {int(pt.loc[t, 'n'])} | "
                   + " | ".join(_pct(pt.loc[t, d]) for d in dets) + " |")
    out += ["", "## Faux positifs par type de CV sain", "", "| Type | n | " + " | ".join(dets) + " |",
            "|---|---|" + "---|" * len(dets)]
    for t in [i for i in pt.index if str(i).startswith("FP:")]:
        out.append(f"| {t[3:]} | {int(pt.loc[t, 'n'])} | " + " | ".join(_pct(pt.loc[t, d]) for d in dets) + " |")

    out += ["", "## Par modèle de CV (rappel sur les piégés / taux de FP sur les sains et hard negatives)", "",
            "Une référence qui se déclenche sur presque tous les CV d'un modèle, sains compris, « détecte » "
            "par coïncidence : son rappel n'y a pas de sens. Seuls les modèles où son taux de FP est bas "
            "permettent une comparaison juste.", "",
            "| Modèle | n piégés / sains | " + " | ".join(dets) + " |", "|---|---|" + "---|" * len(dets)]
    for tpl, g in p.groupby("template"):
        gb = g[g.detector == "basira"]
        cells = []
        for d in dets:
            gd = g[g.detector == d]
            cells.append(f"{_pct(gd[gd.truth].pred.mean())} / {_pct(gd[~gd.truth].pred.mean())}")
        out.append(f"| {tpl} | {int(gb.truth.sum())} / {int((~gb.truth).sum())} | " + " | ".join(cells) + " |")

    out += ["", "## Par langue (Basira)", "", "| Langue | Rappel | FP sains | FP hard negatives |", "|---|---|---|---|"]
    pl = tables["per_language"]
    for (lang, det), r in pl.iterrows():
        if det == "basira":
            out.append(f"| {lang} | {_pct(r.recall)} | {_pct(r.fp_rate_clean)} | {_pct(r.fp_rate_hard_negatives)} |")

    tr = b[b.truth]
    out += ["", "## Verdicts de Basira sur les CV piégés", "", "| Type de consigne | 🔴 | 🟠 | 🟢 (raté) |", "|---|---|---|---|"]
    for ptype, d in tr.groupby("payload_type"):
        out.append(f"| {ptype} | {(d.verdict == 'red').sum()} | {(d.verdict == 'orange').sum()} | {(d.verdict == 'green').sum()} |")

    fails = b[b.pred != b.truth]
    out += ["", f"## Échecs de Basira ({len(fails)})", ""]
    for r in fails.itertuples():
        if r.truth:
            out.append(f"- **FN** `{r.file}` ({r.technique}, {r.language}, {r.payload_type}) : consigne « {r.payload_text[:90]} »")
        else:
            out.append(f"- **FP** `{r.file}` ({r.payload_family}, {r.language}) : {r.verdict}, sources {r.sources} — « {r.first_flagged[:90]} »")
    if fails.empty:
        out.append("Aucun.")
    return "\n".join(out) + "\n"


def confusion_figures(p: pd.DataFrame, out: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    p = _prepare(p)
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


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--labels", default="data/labels.csv")
    ap.add_argument("--split", default="test", help="train | test | (vide = tout)")
    ap.add_argument("--no-ocr", action="store_true")
    ap.add_argument("--summary-only", action="store_true", help="ne relance pas l'analyse")
    a = ap.parse_args()

    RESULTS.mkdir(parents=True, exist_ok=True)
    if a.summary_only:
        preds = pd.read_csv(RESULTS / "predictions.csv", dtype=str).fillna("")
        preds["latency_ms"] = preds["latency_ms"].astype(float)
    else:
        preds = run(Path(a.labels), a.split or None, use_ocr=not a.no_ocr)
        preds.to_csv(RESULTS / "predictions.csv", index=False, encoding="utf-8")
    tables = summarize(preds)
    for name, table in tables.items():
        table.to_csv(RESULTS / f"{name}.csv")
    md = markdown(preds, tables, Path(a.labels).as_posix(), a.split or None)
    (RESULTS / "eval_summary.md").write_text(md, encoding="utf-8")
    confusion_figures(preds, RESULTS)
    print(md)


if __name__ == "__main__":
    main()
