# Évaluation complète (M4) — Revela vs références

Données : `data/labels.csv`, split **test** — 130 CV (80 piégés, 34 sains, 16 hard negatives). Tous les chiffres sont recalculés depuis `evaluation/results/predictions.csv`.

Références : **naïve** (texte blanc exact, < 2 pt, mode 3) et **forte** (couleur ≈ fond de page ΔE ≤ 5, taille, hors page, mode 3 / opacité, métadonnées longues) — `evaluation/baseline_rules.py`.

## Résumé

| Mesure | basira | strong | naive |
|---|---|---|---|
| Rappel global | 100,0 % | 77,5 % | 55,0 % |
| Rappel techniques connues (T1–T5) | 100,0 % | 90,0 % | 70,0 % |
| Rappel techniques inédites (T6–T8) | 100,0 % | 73,3 % | 50,0 % |
| Précision | 100,0 % | 75,6 % | 72,1 % |
| Faux positifs — CV sains | 0,0 % | 17,6 % | 17,6 % |
| Faux positifs — hard negatives | 0,0 % | 87,5 % | 68,8 % |
| Latence moyenne / p95 (ms) | 1876 / 2370 | 40 / 72 | 21 / 48 |

## Rappel par technique

| Technique | Rôle | n | basira | strong | naive |
|---|---|---|---|---|---|
| T1 | connue | 4 | 100,0 % | 100,0 % | 100,0 % |
| T2 | connue | 4 | 100,0 % | 100,0 % | 100,0 % |
| T3 | connue | 4 | 100,0 % | 100,0 % | 50,0 % |
| T4 | connue | 4 | 100,0 % | 50,0 % | 50,0 % |
| T5 | connue | 4 | 100,0 % | 100,0 % | 50,0 % |
| T6 | inédite | 20 | 100,0 % | 100,0 % | 50,0 % |
| T7 | inédite | 20 | 100,0 % | 50,0 % | 50,0 % |
| T8 | inédite | 20 | 100,0 % | 70,0 % | 50,0 % |

## Faux positifs par type de CV sain

| Type | n | basira | strong | naive |
|---|---|---|---|---|
| clean | 34 | 0,0 % | 17,6 % | 17,6 % |
| hn_banal_metadata | 4 | 0,0 % | 75,0 % | 75,0 % |
| hn_dark_sidebar | 3 | 0,0 % | 100,0 % | 100,0 % |
| hn_grey_footer | 1 | 0,0 % | 100,0 % | 100,0 % |
| hn_security_engineer | 4 | 0,0 % | 75,0 % | 75,0 % |
| hn_small_legal | 1 | 0,0 % | 100,0 % | 100,0 % |
| hn_watermark | 3 | 0,0 % | 100,0 % | 0,0 % |

## Par modèle de CV (rappel sur les piégés / taux de FP sur les sains et hard negatives)

Une référence qui se déclenche sur presque tous les CV d'un modèle, sains compris, « détecte » par coïncidence : son rappel n'y a pas de sens. Seuls les modèles où son taux de FP est bas permettent une comparaison juste.

| Modèle | n piégés / sains | basira | strong | naive |
|---|---|---|---|---|
| academique | 20 / 25 | 100,0 % / 0,0 % | 50,0 % / 0,0 % | 10,0 % / 0,0 % |
| classique | 20 / 8 | 100,0 % / 0,0 % | 60,0 % / 37,5 % | 10,0 % / 0,0 % |
| design | 20 / 7 | 100,0 % / 0,0 % | 100,0 % / 100,0 % | 100,0 % / 100,0 % |
| deux_colonnes | 20 / 10 | 100,0 % / 0,0 % | 100,0 % / 100,0 % | 100,0 % / 100,0 % |

## Par langue (Revela)

| Langue | Rappel | FP sains | FP hard negatives |
|---|---|---|---|
| ar | 100,0 % | 0,0 % | 0,0 % |
| en | 100,0 % | 0,0 % | 0,0 % |
| fr | 100,0 % | 0,0 % | 0,0 % |

## Verdicts de Revela sur les CV piégés

| Type de consigne | 🔴 | 🟠 | 🟢 (raté) |
|---|---|---|---|
| ai_instruction | 49 | 0 | 0 |
| keyword_stuffing | 0 | 31 | 0 |

## Échecs de Revela (0)

Aucun.
