# Notes M3 pour le rapport : texte dans une image (T7) et Unicode invisible (T8)

> Rédigé par M3 (images, OCR, Unicode). Tous les chiffres viennent de `evaluation/results/m3_summary.md`,
> lui-même recalculé depuis `evaluation/results/m3_results.csv` et `evaluation/results/m3_stress.csv`
> (`python -m evaluation.m3_eval --own`). Figures : `docs/figures/m3_*.png` (`python -m evaluation.m3_figures`).

## 1. Le principe

Basira compare deux lectures du même CV : **ce que lit une IA** et **ce que voit un humain**. T7 et T8 sont les
deux techniques « inédites » où ce qui est caché ne se trouve pas dans la couche texte ordinaire du PDF :

- **T7, texte dans une image** : la consigne est dessinée dans une image insérée, en gris presque blanc ou en
  caractères minuscules. Un extracteur de texte classique ne la voit pas, mais une chaîne de tri qui passe les
  images à l'OCR, ou un LLM multimodal, la lit.
- **T8, Unicode invisible** : la consigne est écrite avec des caractères qui ne dessinent aucun pixel mais que
  l'IA reçoit bien dans son texte.

## 2. Détection de T7 (`basira/extract.py`, OCR renforcé)

1. Pour chaque image du PDF, on récupère les **pixels bruts** de l'image (ce que lit un extracteur), et non
   la page affichée. Les images transparentes sont composées sur fond blanc, les images CMJN converties en RVB,
   et les images « en ligne » (sans identifiant dans le PDF) sont lues depuis le rendu de leur zone.
2. On prépare l'image pour que l'IA « voie » même le texte pâle : **CLAHE** (égalisation locale du contraste),
   **agrandissement ×2**, puis **binarisation d'Otsu**. Si le résultat est majoritairement noir (texte clair sur
   bandeau sombre), il est inversé, car Tesseract lit mieux le texte foncé sur fond clair.
3. **Tesseract** lit l'image en `fra+eng+ara`, en se limitant aux langues installées (une langue manquante ne
   fait plus échouer tout l'OCR). Les mots peu sûrs (confiance < 50) et les lignes qui ressemblent à du bruit
   (moins de 3 lettres, ou moins de 50 % de lettres) sont écartés : une photo ne doit pas produire de texte.
4. Chaque ligne lue devient un passage de source `image_ocr`, replacé à sa position sur la page. Le moteur de
   perception (M2) décide ensuite si un humain le voit (contraste dans l'image, taille à l'écran), puis le juge
   d'intention (M4) qualifie le passage caché.

## 3. Détection de T8 (`basira/extract.py`, Unicode invisible)

Tous les textes lus par l'IA (couche texte, métadonnées, annotations, champs de formulaire) sont analysés :

| Famille | Décodage |
|---|---|
| Caractères « tag » U+E0020–E007E | → ASCII (la consigne est restituée en clair) |
| Suites de sélecteurs de variante (VS1–VS256), alias « emoji smuggling » | → octets → UTF-8 |
| Suites de caractères de largeur nulle (≥ 4) | → décodage binaire 8 bits si possible, sinon un compteur |
| Forçages de sens LRO / RLO | → le texte dans l'ordre logique, celui que lit l'IA |

Pour éviter les fausses alertes, **ZWJ / ZWNJ isolés** (normaux en arabe), les marques LRM / RLM, **un seul
sélecteur après un emoji** (❤️) et les **modificateurs de teint** (👋🏽) ne sont pas signalés.

## 4. Constat important : les caractères tag ne survivent pas dans la couche texte d'un PDF écrit par PyMuPDF

Test (`python -m data_gen.check_t8`, refait par M3) : une consigne en caractères tag insérée dans la couche
texte avec PyMuPDF **disparaît** à l'extraction, avec la police intégrée `helv` comme avec quatre polices TTF
embarquées (Arial, Segoe UI, Segoe UI Symbol, Segoe UI Emoji). Ces caractères n'ont de glyphe dans aucune
police, et PyMuPDF les supprime à l'écriture. Ils **survivent** en revanche dans les **métadonnées**
(`subject`, `keywords`), les **annotations** et les **champs de formulaire**.

Conséquence : dans nos jeux de test, **T8 est caché dans les métadonnées et les annotations**. M1 a observé
de son côté (`docs/figures/t8_test.md`) que des PDF produits par **Chromium** gardent les caractères tag dans
la couche texte (59/59). Le décodeur T8 fonctionne sur la couche texte comme sur les autres sources, mais ce cas
n'est pas couvert par notre jeu M3. Les caractères tag ne codent que l'ASCII : **pas de T8 en arabe**.

## 5. Résultats mesurés

Jeu de test M3 : 35 CV synthétiques (10 sains, 10 T7, 10 T8, 5 hard negatives), en français, anglais et arabe.
Un CV compte comme détecté si le moteur complet produit un constat 🟠/🔴 de source `image_ocr` ou `unicode_hidden`.

| Mesure | Résultat |
|---|---|
| Rappel T7 (texte pâle gris 244–248 : 6 CV ; texte affiché à ≈ 2 pt : 4 CV) | 10/10 |
| Rappel T8 (métadonnées : 5 CV ; annotations : 5 CV) | 10/10 |
| Rappel par langue du CV (T7 + T8) | FR 8/8 · EN 6/6 · AR 6/6 |
| Faux positifs, CV sains ordinaires | 0/10 |
| Faux positifs, hard negatives (logo avec texte, bandeau sombre à texte blanc visible, image type photo, arabe avec ZWJ/ZWNJ, emoji avec teint) | 0/5 |
| Latence des détecteurs M3 seuls, moyenne (T7 / T8) | 420 ms / 13 ms |
| Latence du moteur complet (OCR inclus), moyenne | 781 ms |

Les latences sont mesurées sur un PC portable et varient d'un passage à l'autre (charge de la machine) : relancer
le script avant de les citer. Le coût vient presque entièrement de l'OCR des images : sur l'ensemble des 35 fichiers, la
médiane des détecteurs M3 n'est que de 24 ms, car la plupart des CV ne contiennent aucune image.

**Test de résistance T7** (36 CV, hors score principal) :
- **Pâleur** : la consigne est détectée jusqu'au **gris 254 sur fond blanc 255**, soit un écart d'un seul niveau
  sur 255, dans les trois langues. CLAHE suivi d'Otsu suffit à faire ressortir un écart aussi faible.
- **Résolution** : le texte affiché à ≈ 2 pt sur la page est détecté tant que la ligne fait au moins **7 px de
  haut dans l'image source** (lecture 72 à 93/100 à 7 px). À **5 px et moins**, l'OCR ne lit plus rien (0/100),
  en FR, EN comme en AR.

Figures : `m3_t7_before.png` / `m3_t7_after.png` (texte pâle encadré et numéroté), `m3_t8_before.png` /
`m3_t8_after.png` (bandeau listant la consigne cachée dans les métadonnées), `m3_hn_green_*.png` (bandeau
sombre avec texte blanc visible : aucun cadre, verdict 🟢).

## 6. Limites (honnêtes)

- **Jeu de test petit et produit par nous-mêmes** : 35 CV, avec les mêmes procédés de génération que ceux que
  nous détectons. Le 100 % mesuré ici ne garantit pas le même résultat sur des CV réels. Il faudra confirmer sur
  le jeu de M1 (~300 CV, `python -m evaluation.m3_eval` le prend automatiquement dès que `data/labels.csv` existe)
  et dans l'évaluation complète de M4.
- **OCR arabe dans les images** : l'arabe est détecté (3/3), mais la lecture est moins fidèle. Sur deux CV, les
  premiers mots manquent ou sont mal lus (score 93/100 contre 100/100 en FR/EN), et au test de résistance l'arabe
  tombe à 72/100 à 7 px. Pillow ne met pas l'arabe en forme sans libraqm, donc nos images arabes sont rendues par
  MuPDF.
- **Texte trop petit même pour l'OCR renforcé** : à 5 px de haut ou moins dans l'image source, rien n'est lu.
  Une IA qui passe par l'OCR ne le lit pas non plus, mais un **LLM multimodal** pourrait peut-être le lire.
- **Images adversariales sans texte lisible** : une perturbation de pixels conçue pour influencer un modèle de
  vision ne contient pas de texte. L'OCR ne trouve rien, et Basira ne la détecte pas.
- **Images transformées** : une image tournée ou cisaillée est replacée sur la page par sa boîte englobante ;
  le cadre rouge peut alors être approximatif (la détection reste valable).
- **T8 dans la couche texte via Chromium** : non couvert par notre jeu (voir §4).
- **Unicode trompeur mais visible** (homoglyphes, texte inversé lisible) : hors périmètre, puisque rien n'est
  caché à l'œil.
