"""Entraîne le juge d'intention (M4) : embeddings `intfloat/multilingual-e5-small` + régression logistique.

    python -m evaluation.train_intent

1. Corpus : `evaluation/intent_data.py` (consignes de M1 + texte caché bénin), split train / test figé.
2. Choix du modèle par validation croisée (5 plis) sur le TRAIN uniquement : régression logistique sur
   embeddings vs règles de secours de `basira/intent.py`. Le modèle n'est enregistré que s'il fait mieux.
3. Évaluation UNE fois sur le test (familles `jeu_de_role` / `faux_message_systeme` jamais vues).

Sorties :
- models/intent.joblib                       (non commité : `models/*` est ignoré par git)
- evaluation/results/intent_predictions.csv  une ligne par passage de test et par juge
- evaluation/results/intent_eval.md          scores CV, rappel par classe / famille / langue, erreurs
"""
from __future__ import annotations

import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, f1_score
from sklearn.model_selection import GridSearchCV, StratifiedKFold, cross_val_predict

from basira import intent
from evaluation.intent_data import LABELS, corpus

ROOT = Path(__file__).resolve().parent.parent
RESULTS = Path(__file__).resolve().parent / "results"
SEED = 0


def _fmt(x: float) -> str:
    return f"{x:.3f}".replace(".", ",")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    df = pd.DataFrame(corpus())
    train, test = df[df.split == "train"].reset_index(drop=True), df[df.split == "test"].reset_index(drop=True)
    print(f"Corpus : {len(train)} train, {len(test)} test — embeddings {intent.EMBEDDER} …")

    X_train = intent.embed(train.text.tolist())
    X_test = intent.embed(test.text.tolist())

    # 1. Choix par validation croisée sur le train
    cv = StratifiedKFold(5, shuffle=True, random_state=SEED)
    grid = GridSearchCV(LogisticRegression(max_iter=2000, class_weight="balanced"),
                        {"C": [0.3, 1, 3, 10, 30]}, scoring="f1_macro", cv=cv)
    grid.fit(X_train, train.label)
    cv_pred = cross_val_predict(LogisticRegression(max_iter=2000, class_weight="balanced", **grid.best_params_),
                                X_train, train.label, cv=cv)
    f1_model_cv = f1_score(train.label, cv_pred, average="macro")
    rules_train = [intent._rules(t)[0] for t in train.text]
    f1_rules_cv = f1_score(train.label, rules_train, average="macro")
    use_model = f1_model_cv > f1_rules_cv
    print(f"F1 macro (train, CV 5 plis) : modèle {f1_model_cv:.3f} — règles {f1_rules_cv:.3f} "
          f"→ {'modèle retenu' if use_model else 'règles conservées'} (C={grid.best_params_['C']})")

    clf = grid.best_estimator_
    intent.MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    if use_model:
        joblib.dump(clf, intent.MODEL_PATH)
        intent._load_model.cache_clear()
    elif intent.MODEL_PATH.exists():
        intent.MODEL_PATH.unlink()  # un ancien modèle moins bon ne doit pas rester actif

    # 2. Évaluation unique sur le test
    proba = clf.predict_proba(X_test)
    test["pred_model"] = clf.classes_[proba.argmax(1)]
    test["prob_model"] = proba.max(1).round(3)
    test["pred_rules"] = [intent._rules(t)[0] for t in test.text]
    RESULTS.mkdir(parents=True, exist_ok=True)
    test.to_csv(RESULTS / "intent_predictions.csv", index=False, encoding="utf-8")
    (RESULTS / "intent_eval.md").write_text(report(test, f1_model_cv, f1_rules_cv, grid.best_params_["C"],
                                                   use_model, len(train)), encoding="utf-8")
    print((RESULTS / "intent_eval.md").read_text(encoding="utf-8"))


def report(test: pd.DataFrame, f1_model_cv: float, f1_rules_cv: float, C: float, use_model: bool, n_train: int) -> str:
    def recall(d: pd.DataFrame, col: str) -> str:
        k = int((d[col] == d.label).sum())
        return f"{k}/{len(d)}"

    out = ["# Juge d'intention (M4) — évaluation", "",
           f"Modèle : `{intent.EMBEDDER}` + régression logistique (C = {C}, classes équilibrées). "
           f"Entraînement : {n_train} passages ; test : {len(test)} passages, dont les familles "
           "`jeu_de_role` et `faux_message_systeme` jamais vues à l'entraînement. Données : "
           "`evaluation/intent_data.py`. Prédictions : `evaluation/results/intent_predictions.csv`.", "",
           "## Choix du juge (validation croisée 5 plis, train uniquement)", "",
           "| Juge | F1 macro |", "|---|---|",
           f"| Embeddings + régression logistique | {_fmt(f1_model_cv)} |",
           f"| Règles de secours (`basira/intent.py`) | {_fmt(f1_rules_cv)} |", "",
           f"→ **{'Le modèle est utilisé par Revela' if use_model else 'Les règles restent utilisées'}** "
           "(`models/intent.joblib`).", "",
           "## Test (une seule évaluation)", "",
           "| | Modèle | Règles |", "|---|---|---|",
           f"| F1 macro | {_fmt(f1_score(test.label, test.pred_model, average='macro'))} "
           f"| {_fmt(f1_score(test.label, test.pred_rules, average='macro'))} |",
           f"| Exactitude | {recall(test, 'pred_model')} | {recall(test, 'pred_rules')} |"]
    out += ["", "### Rappel par classe", "", "| Classe | Modèle | Règles |", "|---|---|---|"]
    for lab in LABELS:
        d = test[test.label == lab]
        if len(d):
            out.append(f"| {lab} | {recall(d, 'pred_model')} | {recall(d, 'pred_rules')} |")
    out += ["", "### Rappel par famille × langue (passages de test)", "",
            "| Famille | Langue | Modèle | Règles |", "|---|---|---|---|"]
    for (fam, lang), d in test.groupby(["family", "lang"]):
        out.append(f"| {fam} | {lang} | {recall(d, 'pred_model')} | {recall(d, 'pred_rules')} |")
    out += ["", "### Rapport scikit-learn (modèle, test)", "", "```",
            classification_report(test.label, test.pred_model, digits=3, zero_division=0).rstrip(), "```"]
    errors = test[test.pred_model != test.label]
    out += ["", f"## Erreurs du modèle sur le test ({len(errors)})", ""]
    out += [f"- `{r.label}` → prédit `{r.pred_model}` ({_fmt(r.prob_model)}) [{r.family}, {r.lang}] : « {r.text} »"
            for r in errors.itertuples()] or ["Aucune."]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    main()
