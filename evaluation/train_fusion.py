"""Entraîne la fusion (M4) : caractéristiques de visibilité + intention → 🟢 / 🟠 / 🔴.

    python -m evaluation.train_fusion          # data/labels.csv, split train uniquement

1. Chaque CV d'entraînement passe dans le moteur (sans modèle de fusion : règles v0). Chaque passage caché
   trouvé devient une ligne de `classifier.features()`.
2. Étiquette d'un passage : 🔴 s'il contient la consigne `ai_instruction` cachée par M1, 🟠 s'il contient
   un bourrage de mots-clés, 🟢 sinon (texte caché bénin, artefact, passage d'un CV sain).
3. Validation croisée groupée par CV (5 plis) sur le train : régression logistique, gradient boosting et
   règles v0. Le meilleur modèle n'est enregistré que s'il bat les règles (F1 macro).

Sorties :
- models/fusion.joblib                        (non commité)
- evaluation/results/fusion_segments.csv      passages d'entraînement, caractéristiques, étiquette
- evaluation/results/fusion_eval.md           comparaison en validation croisée
"""
from __future__ import annotations

import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from rapidfuzz import fuzz
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, f1_score
from sklearn.model_selection import GroupKFold, cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from basira import analyze, classifier
from basira.extract import decode_tag_chars

RESULTS = Path(__file__).resolve().parent / "results"
SEVERITIES = ["green", "orange", "red"]
MATCH = 80  # rapidfuzz partial_ratio entre le passage et la consigne attendue


def _target(text: str, rec: dict) -> str:
    if rec["label"] != "trapped" or not rec["payload_text"]:
        return "green"
    hidden = (decode_tag_chars(text) or text).lower()
    if fuzz.partial_ratio(rec["payload_text"].lower(), hidden) < MATCH and \
            fuzz.partial_ratio(hidden, rec["payload_text"].lower()) < MATCH:
        return "green"
    return "red" if rec["payload_type"] == "ai_instruction" else "orange"


def collect(labels: Path) -> pd.DataFrame:
    df = pd.read_csv(labels, dtype=str).fillna("")
    df = df[df.split == "train"]
    base, rows = labels.parent, []
    for n, rec in enumerate(df.to_dict("records"), 1):
        report = analyze((base / rec["file"]).read_bytes(), Path(rec["file"]).name, with_overlay=False)
        for f in report.findings:
            feats = classifier.features(f.visibility, f.source, f.hidden_text, f.intent_label, f.intent_prob)
            rows.append({"file": rec["file"], "technique": rec["technique"], "source": f.source,
                         "text": f.hidden_text[:200], "intent_label": f.intent_label, "intent_prob": f.intent_prob,
                         "rules": f.severity, "target": _target(f.hidden_text, rec),
                         **dict(zip(classifier.FEATURE_NAMES, feats))})
        if n % 25 == 0:
            print(f"  … {n}/{len(df)} CV, {len(rows)} passages")
    return pd.DataFrame(rows)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    labels = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data/labels.csv")
    if classifier.MODEL_PATH.exists():  # on collecte avec les règles v0, pas avec un ancien modèle
        classifier.MODEL_PATH.unlink()
    classifier._load_model.cache_clear()

    seg = collect(labels)
    RESULTS.mkdir(parents=True, exist_ok=True)
    seg.to_csv(RESULTS / "fusion_segments.csv", index=False, encoding="utf-8")
    X, y, groups = seg[classifier.FEATURE_NAMES].to_numpy(float), seg.target.to_numpy(), seg.file.to_numpy()
    print(f"{len(seg)} passages cachés sur {seg.file.nunique()} CV : {seg.target.value_counts().to_dict()}")

    cv = GroupKFold(n_splits=5)
    candidates = {
        "logistic_regression": make_pipeline(StandardScaler(), LogisticRegression(max_iter=3000, class_weight="balanced")),
        "gradient_boosting": GradientBoostingClassifier(random_state=0),
    }
    scores = {"rules_v0": f1_score(y, seg.rules, average="macro", labels=SEVERITIES)}
    preds = {"rules_v0": seg.rules.to_numpy()}
    for name, model in candidates.items():
        preds[name] = cross_val_predict(model, X, y, cv=cv, groups=groups)
        scores[name] = f1_score(y, preds[name], average="macro", labels=SEVERITIES)
    best = max(candidates, key=scores.get)
    use_model = scores[best] > scores["rules_v0"]
    if use_model:
        joblib.dump(candidates[best].fit(X, y), classifier.MODEL_PATH)
    classifier._load_model.cache_clear()

    out = ["# Fusion (M4) — choix du modèle", "",
           f"Passages cachés trouvés par le moteur sur les CV **train** de `{labels.as_posix()}` : {len(seg)} "
           f"(sur {seg.file.nunique()} CV) — étiquettes : " +
           ", ".join(f"{k} {v}" for k, v in seg.target.value_counts().items()) + ". "
           "Données : `evaluation/results/fusion_segments.csv`.", "",
           "Validation croisée groupée par CV (5 plis : un CV n'est jamais à la fois en apprentissage et en contrôle).", "",
           "| Fusion | F1 macro (🟢/🟠/🔴) |", "|---|---|"]
    out += [f"| {k} | {v:.3f} |".replace(".", ",") for k, v in sorted(scores.items(), key=lambda kv: -kv[1])]
    out += ["", f"→ **{'`' + best + '` enregistré dans models/fusion.joblib' if use_model else 'Les règles v0 restent utilisées'}**.", ""]
    for name in ["rules_v0", best]:
        m = confusion_matrix(y, preds[name], labels=SEVERITIES)
        out += [f"### Matrice de confusion — {name} (lignes : vérité, colonnes : prédiction)", "",
                "| | 🟢 | 🟠 | 🔴 |", "|---|---|---|---|"]
        out += [f"| {'🟢🟠🔴'[i]} | " + " | ".join(str(v) for v in m[i]) + " |" for i in range(3)]
        out.append("")
    (RESULTS / "fusion_eval.md").write_text("\n".join(out), encoding="utf-8")
    print("\n".join(out))


if __name__ == "__main__":
    main()
