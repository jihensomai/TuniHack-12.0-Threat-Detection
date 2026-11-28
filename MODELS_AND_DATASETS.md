# Modèles, API et jeux de données utilisés

> Liste obligatoire (TuniHack 12.0). **Aucune API cloud** n'est utilisée : tout tourne en local.
> Les versions exactes sont à figer au gel du code (05:30, tag `v1.0`) avec `pip freeze` et `ollama list`.

## Modèles

| Modèle | Usage dans Basira | Source / licence | Version |
|---|---|---|---|
| `intfloat/multilingual-e5-small` | Embeddings du juge d'intention (`basira/intent.py`) | Hugging Face — MIT | _à compléter_ |
| Régression logistique / gradient boosting (scikit-learn) | Juge d'intention + fusion (`intent.py`, `classifier.py`), entraînés par l'équipe sur nos données synthétiques | — | `models/*.joblib` |
| Ollama `qwen2.5:7b-instruct` / `qwen2.5:3b-instruct` | « IA victime » de tri des CV (`screener/rank.py`) ; option : juge zero-shot | Alibaba Qwen — Apache 2.0 | _à compléter (`ollama list`)_ |
| `protectai/deberta-v3-base-prompt-injection-v2` | (optionnel) référence générique d'injection sur texte brut | Hugging Face — Apache 2.0 | _si utilisé_ |
| Tesseract OCR + données `fra`, `ara`, `eng` | OCR renforcé (vue IA) et OCR simple (vue humaine) | Apache 2.0 | _à compléter_ |

## Bibliothèques principales

PyMuPDF (AGPL), OpenCV, NumPy, Pillow, RapidFuzz, pytesseract, scikit-learn, sentence-transformers,
FastAPI, Uvicorn, Streamlit, pandas, matplotlib, Faker, Jinja2, Playwright/Chromium.

## Logiciels tiers

| Logiciel | Usage |
|---|---|
| Odoo 17 Community (Docker) | ATS de démonstration (module Recrutement) |
| PostgreSQL 15 | Base de données d'Odoo |
| Ollama | Exécution locale des LLM |

## Jeux de données

- **Tous les CV sont synthétiques, générés par l'équipe** (`data_gen/`, Faker) : aucune donnée personnelle réelle.
- ~300 CV FR / EN / AR, 4 familles de modèles ; 150 sains (dont 50 hard negatives), 150 piégés (T1–T8).
- Étiquettes : `data/labels.csv` (`file, label, technique, language, template, payload_type, split`).
- Aucun jeu de données externe n'est utilisé.
