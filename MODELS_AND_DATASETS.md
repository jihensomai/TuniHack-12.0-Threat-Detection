# Modèles, API et jeux de données utilisés

> Liste obligatoire (TuniHack 12.0). **Aucune API cloud** n'est utilisée : tout tourne en local.
> Les versions exactes sont à figer au gel du code (05:30, tag `v1.0`) avec `pip freeze` et `ollama list`.

## Modèles

| Modèle | Usage dans Basira | Source / licence | Version |
|---|---|---|---|
| `intfloat/multilingual-e5-small` | Embeddings du juge d'intention (`basira/intent.py`) | Hugging Face — MIT | révision `614241f6` (sentence-transformers 6.3.0) |
| Régression logistique / gradient boosting (scikit-learn) | Juge d'intention + fusion (`intent.py`, `classifier.py`), entraînés par l'équipe sur nos données synthétiques (`evaluation/train_intent.py`, `evaluation/train_fusion.py`) | scikit-learn 1.9.1 — BSD-3 | `models/intent.joblib` (C = 3), `models/fusion.joblib` (régression logistique) — non commités, à régénérer |
| Ollama `qwen2.5:7b-instruct` / `qwen2.5:3b-instruct` | « IA victime » de tri des CV (`screener/rank.py`) ; option : juge zero-shot | Alibaba Qwen — Apache 2.0 (variante 3B : licence Qwen Research) | `qwen2.5:3b-instruct`, ID `357c53fb659c` (Ollama 0.40.19) |
| `protectai/deberta-v3-base-prompt-injection-v2` | (optionnel) référence générique d'injection sur texte brut | Hugging Face — Apache 2.0 | _si utilisé_ |
| Tesseract OCR (moteur LSTM) + données `fra`, `eng`, `ara` | OCR renforcé des images, vue IA (`basira/extract.py`, T7) et OCR simple de la page, vue humaine (`basira/visibility.py`) | Apache 2.0 — build Windows UB-Mannheim ; données `tessdata` officielles (github.com/tesseract-ocr/tessdata) | **5.5.3** (`20260724`) ; `eng` livré avec l'installeur, `fra` et `ara` téléchargés depuis `tessdata` (branche `main`) |

## Bibliothèques principales

PyMuPDF (AGPL), OpenCV, NumPy, Pillow, RapidFuzz, pytesseract, scikit-learn, sentence-transformers,
FastAPI, Uvicorn, Streamlit, pandas, matplotlib, Faker, Jinja2, Playwright/Chromium.

Versions utilisées par les détecteurs M3 (texte dans une image, Unicode invisible, preuve visuelle) :

| Bibliothèque | Usage M3 | Licence | Version |
|---|---|---|---|
| PyMuPDF (MuPDF 1.28.6) | Lecture des images insérées, métadonnées / annotations, rendu des pages, génération du jeu de test M3 | AGPL-3.0 | 2.2 |
| OpenCV (`opencv-python-headless`) | Préparation de l'image pour l'OCR renforcé : CLAHE, agrandissement ×2, binarisation d'Otsu | Apache 2.0 | 5.1.0.95 |
| Pillow | Images avant / après avec cadres numérotés et bandeau (`basira/explain.py`) | MIT-CMU (HPND) | 13.0.0 |
| pytesseract | Appel de Tesseract depuis Python | Apache 2.0 | 0.3.13 |
| NumPy | Pixels, composition de la transparence | BSD-3 | 2.5.5 |
| RapidFuzz | Score de lecture de la consigne dans l'évaluation M3 | MIT | 3.14.6 |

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
- **Jeu de test M3** (`python -m evaluation.m3_eval`, écrit dans `data/m3_eval/`, jamais commité) : 35 CV
  synthétiques générés par script (10 sains, 10 T7, 10 T8, 5 hard negatives) + 36 CV du test de résistance T7.
  Noms et parcours fictifs écrits à la main : aucune donnée personnelle réelle.
- Aucun jeu de données externe n'est utilisé.
