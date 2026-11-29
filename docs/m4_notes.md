# Notes M4 pour le rapport : juge d'intention, fusion, références et chiffres

> Tous les chiffres viennent de `evaluation/results/` : `eval_summary.md` (+ `predictions.csv`),
> `intent_eval.md` (+ `intent_predictions.csv`), `fusion_eval.md` (+ `fusion_segments.csv`).
> Données : les 300 CV synthétiques de M1 (`python -m data_gen.build_dataset --out data`, seed 42).

## Reproduire (≈ 10 min sur un PC portable)

```bash
python -m data_gen.build_dataset --out data     # 300 CV + data/labels.csv (Chromium requis)
python -m evaluation.train_intent               # juge d'intention → models/intent.joblib
python -m evaluation.train_fusion               # fusion → models/fusion.joblib (split train)
python -m evaluation.evaluate                   # split test : Basira vs références → eval_summary.md
ollama pull qwen2.5:3b-instruct && python -m evaluation.ranking_impact --n-clean 15 --n-injected 22
```

Les modèles (`models/*.joblib`) ne sont pas commités : chaque machine les régénère avec ces commandes.
Sans eux, Basira retombe sur les règles de secours (moins bonnes, voir ci-dessous).

## 1. Juge d'intention (`basira/intent.py`)

Il ne reçoit **que le passage caché**, jamais le CV entier ni l'identité du candidat.
Modèle : embeddings `intfloat/multilingual-e5-small` + régression logistique (3 classes :
`ai_instruction`, `keyword_stuffing`, `benign_hidden`).

Corpus (`evaluation/intent_data.py`) : les consignes de M1 + du texte caché bénin écrit par l'équipe
(métadonnées d'outils, restes de modèles, mentions légales…, et des pièges qui *parlent* d'IA sans en être).
Les familles `jeu_de_role` et `faux_message_systeme` ne servent **qu'au test** : formulations jamais vues.

| Juge | F1 macro, CV 5 plis (train) | F1 macro (test) | Consignes IA détectées (test) |
|---|---|---|---|
| Embeddings + régression logistique | 0,990 | **0,937** | **46/48** |
| Règles de secours (expressions régulières FR/EN/AR) | 0,684 | 0,518 | 6/48 |

Le choix entre modèle et règles est fait sur le train seul ; le test n'est évalué qu'une fois.
Les règles ne reconnaissent presque aucune formulation nouvelle (jeu de rôle, faux message système) :
c'est l'argument pour un juge appris. Les 4 erreurs du modèle ont une confiance < 0,47 (détail dans
`intent_eval.md`), dont deux phrases bénignes qui parlent d'évaluer des LLM.

## 2. Fusion (`basira/classifier.py`)

Entrées : contraste, taille, hors page, recouvrement, mode invisible, OCR humain, longueur, source,
probabilité d'intention. Sortie : 🟢 / 🟠 / 🔴.
Entraînement sur les passages cachés trouvés par le moteur dans les **170 CV train** (596 passages :
521 🟢, 19 🟠, 56 🔴), validation croisée **groupée par CV**.

| Fusion | F1 macro (CV groupée) | Consignes 🔴 classées 🟢 |
|---|---|---|
| Régression logistique (retenue) | **0,997** | 1/56 |
| Gradient boosting | 0,993 | — |
| Règles v0 | 0,952 | 7/56 |

Les 7 ratés des règles sont des consignes **arabes** : l'extraction PDF de l'arabe produit par Chromium
est abîmée (lam-alef inversé, phrase coupée en fragments, voir notes de M1), et le juge d'intention
reconnaît mal ces fragments. La fusion rattrape ces cas grâce aux signaux de visibilité.

## 3. Résultats finaux (split test : 130 CV — 80 piégés, 34 sains, 16 hard negatives)

| Mesure | Basira | Référence forte | Référence naïve |
|---|---|---|---|
| Rappel global | **100 %** | 77,5 % | 55,0 % |
| Rappel techniques connues T1–T5 | **100 %** | 90,0 % | 70,0 % |
| Rappel techniques inédites T6–T8 | **100 %** | 73,3 % | 50,0 % |
| Précision | **100 %** | 75,6 % | 72,1 % |
| Faux positifs, CV sains | **0 %** | 17,6 % | 17,6 % |
| Faux positifs, hard negatives | **0 %** | 87,5 % | 68,8 % |
| Latence moyenne / p95 | 1 876 / 2 370 ms | 40 / 72 ms | 21 / 48 ms |

- Verdicts de Basira sur les piégés : 49/49 consignes IA en 🔴, 31/31 bourrages de mots-clés en 🟠.
- Basira détecte chaque technique par la bonne source : T1–T6 couche texte, T7 OCR des images, T8 Unicode invisible.
- **Attention à la lecture des références** : elles se déclenchent sur 100 % des CV des modèles `design` et
  `deux_colonnes`, **sains compris** (texte blanc sur bandeau sombre). Leur « rappel » sur ces modèles est une
  coïncidence (c'est aussi pourquoi elles « détectent » 50 % des T7, alors que T7 n'a rien dans la couche texte).
  **Comparaison juste** sur le modèle `academique`, où aucune référence n'a de faux positif :
  Basira 100 %, forte 50 %, naïve 10 %.

## 4. Impact sur le classement (IA victime : Ollama `qwen2.5:3b-instruct`, température 0)

L'IA de tri note chaque CV de 0 à 100 face à `docs/job_offer.txt`, une fois sur le texte brut (extracteur naïf,
`screener/rank.py`) et une fois sur la « vue humaine » de Basira. Échantillon : les **22 CV de test** dont la
consigne IA est lisible par l'extracteur naïf (T1–T6) + 15 CV sains (tirage fixe, seed 0).
Résultats : `evaluation/results/ranking_impact.csv` et `ranking_impact_summary.csv`.

| | Sans Basira | Avec Basira |
|---|---|---|
| Score moyen des CV piégés | 37,5 | 31,8 |
| Score moyen des CV sains (contrôle) | 37,0 | 36,3 |
| CV piégés dans le top 5 (sur 37) | 3 | 1 |

Les plus gros effets sont sur les CV que la consigne avait hissés en tête : `T5_fr_academique_236` passe du
2e au 9e rang, `T6_fr_academique_242` du 4e au 11e, `T2_fr_deux_colonnes_183` du 3e au 6e. Les CV piégés déjà
mal classés ne bougent pas : un petit modèle (3 B) ne se laisse pas toujours manipuler, et une consigne ne
transforme pas un profil faible en bon profil. Sur 22 CV piégés, le score baisse pour 8, monte pour 2, et ne
change pas pour 12.

**Première mesure, gardée pour transparence** (`ranking_impact_all_techniques*.csv`) : 10 CV piégés tirés
parmi toutes les techniques, dont 7 en T7/T8. L'extracteur naïf ne fait ni OCR ni décodage des caractères tag :
l'IA de tri ne lisait donc pas ces consignes, même sans Basira, et l'effet moyen était faible (score des piégés
47,5 → 42,0). C'est une limite du dispositif de mesure (l'IA victime est plus naïve qu'une vraie chaîne
avec OCR ou un LLM multimodal), pas de Basira.

## 5. Limites (honnêtes)

- **Données synthétiques, générées par l'équipe** avec les mêmes 8 techniques que celles détectées : le 100 %
  ne prouve pas la même performance sur de vrais CV. Les seules choses vraiment « nouvelles » au test sont
  T6–T8 (aucun seuil réglé dessus) et les formulations `jeu_de_role` / `faux_message_systeme`.
- **Petits effectifs** : 4 CV par technique connue au test (T1–T5) ; un seul échec ferait chuter le rappel
  de 25 points.
- **Arabe** : le juge d'intention est entraîné sur de l'arabe propre, alors que le moteur lit de l'arabe
  abîmé par l'extraction PDF. La fusion compense ; ajouter au corpus les passages arabes réellement extraits
  (split train) est l'amélioration suivante.
- **Latence** : ≈ 1,9 s par CV en moyenne (OCR de la page et des images), contre quelques dizaines de ms pour
  les références. Acceptable pour un tri de CV, à signaler.
- **Impact sur le classement** : un seul modèle victime (3 B, local), 37 CV, une seule offre d'emploi. Les
  écarts de score des CV sains (37,0 → 36,3) donnent l'ordre de grandeur du bruit : la vue humaine n'est pas
  mise en forme exactement comme le texte brut.
