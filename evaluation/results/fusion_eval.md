# Fusion (M4) — choix du modèle

Passages cachés trouvés par le moteur sur les CV **train** de `data/labels.csv` : 596 (sur 170 CV) — étiquettes : green 521, red 56, orange 19. Données : `evaluation/results/fusion_segments.csv`.

Validation croisée groupée par CV (5 plis : un CV n'est jamais à la fois en apprentissage et en contrôle).

| Fusion | F1 macro (🟢/🟠/🔴) |
|---|---|
| logistic_regression | 0,997 |
| gradient_boosting | 0,993 |
| rules_v0 | 0,952 |

→ **`logistic_regression` enregistré dans models/fusion.joblib**.

### Matrice de confusion — rules_v0 (lignes : vérité, colonnes : prédiction)

| | 🟢 | 🟠 | 🔴 |
|---|---|---|---|
| 🟢 | 521 | 0 | 0 |
| 🟠 | 0 | 19 | 0 |
| 🔴 | 7 | 2 | 47 |

### Matrice de confusion — logistic_regression (lignes : vérité, colonnes : prédiction)

| | 🟢 | 🟠 | 🔴 |
|---|---|---|---|
| 🟢 | 521 | 0 | 0 |
| 🟠 | 0 | 19 | 0 |
| 🔴 | 1 | 0 | 55 |
