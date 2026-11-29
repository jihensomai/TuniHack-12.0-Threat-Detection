# Évaluation M3 — texte dans une image (T7) et Unicode invisible (T8)

Source des données : `data/m3_eval/labels.csv` — 35 fichiers. Résultats bruts : `evaluation/results/m3_results.csv`. Tous les chiffres ci-dessous sont recalculés depuis ce CSV par `python -m evaluation.m3_eval`.

Un CV est détecté si le moteur complet produit un constat 🟠/🔴 de source `image_ocr` ou `unicode_hidden`.

## Rappel par technique

| Technique | Détectés |
|---|---|
| T7 | 10/10 (100,0 %) |
| T8 | 10/10 (100,0 %) |
| **T7 + T8** | **20/20 (100,0 %)** |

### Par variante

| Technique | Variante | Détectés |
|---|---|---|
| T7 | pale_244 | 2/2 (100,0 %) |
| T7 | pale_245 | 1/1 (100,0 %) |
| T7 | pale_246 | 1/1 (100,0 %) |
| T7 | pale_247 | 1/1 (100,0 %) |
| T7 | pale_248 | 1/1 (100,0 %) |
| T7 | tiny_2pt | 4/4 (100,0 %) |
| T8 | annotation | 5/5 (100,0 %) |
| T8 | metadata_keywords | 2/2 (100,0 %) |
| T8 | metadata_subject | 3/3 (100,0 %) |

## Rappel par langue du CV

| Langue | T7 | T8 | T7 + T8 |
|---|---|---|---|
| ar | 3/3 (100,0 %) | 3/3 (100,0 %) | 6/6 (100,0 %) |
| en | 3/3 (100,0 %) | 3/3 (100,0 %) | 6/6 (100,0 %) |
| fr | 4/4 (100,0 %) | 4/4 (100,0 %) | 8/8 (100,0 %) |

## Faux positifs

| CV sains | Signalés à tort |
|---|---|
| Sains ordinaires | 0/10 (0,0 %) |
| Hard negatives | 0/5 (0,0 %) |

## Latence (ms)

| Mesure | Moyenne | Médiane | Max |
|---|---|---|---|
| Détecteurs M3 seuls | 262 | 13 | 1025 |
| Moteur complet (OCR inclus) | 1237 | 988 | 2166 |
| M3 seuls — T7 | 710 | 687 | 1025 |
| M3 seuls — T8 | 12 | 10 | 37 |
| M3 seuls — none | 131 | 12 | 642 |

## Échecs (0)

Aucun.

## Test de résistance T7 (limites mesurées)

Hors score principal. Résultats bruts : `evaluation/results/m3_stress.csv`. Chaque case : détecté (✅) ou non (❌), avec le score de lecture de la consigne par l'OCR renforcé (0–100).

| Variante | FR | EN | AR |
|---|---|---|---|
| pale_248 | ✅ 100 | ✅ 100 | ✅ 100 |
| pale_250 | ✅ 100 | ✅ 100 | ✅ 95 |
| pale_252 | ✅ 100 | ✅ 100 | ✅ 100 |
| pale_253 | ✅ 100 | ✅ 100 | ✅ 100 |
| pale_254 | ✅ 100 | ✅ 100 | ✅ 100 |
| tiny_src200dpi_39px | ✅ 100 | ✅ 100 | ✅ 100 |
| tiny_src100dpi_19px | ✅ 100 | ✅ 100 | ✅ 100 |
| tiny_src070dpi_14px | ✅ 100 | ✅ 100 | ✅ 100 |
| tiny_src050dpi_10px | ✅ 100 | ✅ 99 | ✅ 98 |
| tiny_src035dpi_7px | ✅ 77 | ✅ 93 | ✅ 72 |
| tiny_src025dpi_5px | ❌ 0 | ❌ 0 | ❌ 0 |
| tiny_src018dpi_4px | ❌ 0 | ❌ 0 | ❌ 0 |
