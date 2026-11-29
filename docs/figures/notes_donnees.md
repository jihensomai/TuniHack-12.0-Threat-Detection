# Notes sur les données (M1) — pour le rapport

Constats faits pendant la génération du jeu de données. Rien n'est caché : chaque limite est listée ici.

1. **Chromium fonce le texte clair à l'impression.** Sans `print-color-adjust: exact`, un texte `#FFFFFF`
   devient `#ABABAB` dans le PDF. Tous les modèles imposent `print-color-adjust: exact` (sinon la barre latérale
   « texte blanc sur fond sombre » et T1/T6 seraient faussés).
2. **T8 (caractères Unicode « tag »)** : ils DISPARAISSENT de la couche texte quand PyMuPDF écrit le PDF,
   mais SURVIVENT dans les métadonnées, les annotations et les champs de formulaire. **Surprise : via Chromium
   (HTML → PDF), ils SURVIVENT dans la couche texte (59/59 extraits).** Le jeu de données place T8 uniquement
   dans métadonnées / annotation / champ (comme prévu) ; le cas « couche texte via navigateur » existe donc dans
   la réalité et devrait être couvert par le moteur (à signaler à M2/M3). Détails : `t8_test.md`.
3. **T8 ne peut coder que l'ASCII** (U+E0020–E007E). Les consignes T8 sont en anglais ou en français sans
   accents ; **pas de T8 en arabe**. La colonne `language` reste la langue du CV.
4. **Arabe écrit par PyMuPDF** (`insert_text` / `insert_textbox`) : le texte est stocké en formes de
   présentation et dans l'ordre visuel → une IA le lirait à l'envers. `insert_htmlbox` ignore la police et
   abîme la lettre lam. **Solution retenue** : les consignes arabes (T1–T6) sont rendues par Chromium dans un
   petit PDF, posé sur la page avec `show_pdf_page` (mode 3 obtenu en ajoutant `3 Tr` au flux ; opacité 0 via
   `color: transparent`).
5. **Extraction de l'arabe produit par Chromium** : les ligatures lam-alef (« لا », « الإ ») sont extraites
   inversées (« ال », « اإل »). Cela touche aussi les CV sains arabes : c'est ce que « lit » une IA qui utilise
   PyMuPDF. La validation applique la même inversion au texte attendu. De plus, la ponctuation finale d'une
   phrase arabe est extraite en tête de ligne (ordre RTL), les signes diacritiques (shadda, kasra, tanwin) sont
   extraits déplacés avec des espaces parasites, et les segments latins / chiffres inclus dans une phrase arabe
   (« Docker », « 100 ») sont rendus dans l'ordre visuel. **Validation de l'arabe** : au moins 97 % des lettres de
   la consigne (sans diacritiques, ponctuation ni espaces) doivent être lues à l'endroit où elle a été posée.
   Les CV sains arabes subissent exactement les mêmes artefacts : c'est ce que « lit » réellement une IA.
6. **T7 et l'arabe** : Pillow n'a pas la mise en forme arabe (libraqm absente) → les consignes T7 des CV
   arabes sont en français ou en anglais.
7. **Validation de T7** : elle exige Tesseract (OCR renforcé). Sur une machine sans Tesseract, les T7 ne sont
   PAS produits (la validation échoue volontairement). L'installation Windows (choco) n'avait que `eng` :
   `fra` et `ara` ont été téléchargés depuis github.com/tesseract-ocr/tessdata dans `data/tessdata/`
   (utilisé automatiquement). Scores OCR des T7 validés : ≥ 80 % exigé.
8. **T5 posé sur du texte visible** : à l'extraction, la consigne est entremêlée avec les lignes du CV
   → elle n'est plus lisible proprement par l'IA. Par cohérence, T5 est placé dans une zone vide, comme
   T1/T2/T6. (Les 17 régénérations de T5 de la 1re génération venaient en fait du point 5 : ponctuation arabe.)
9. **Contrôle visuel (docs/figures/dataset_samples/)** : aucune consigne lisible à l'œil. Seule trace : T2
   (0,5–1 pt) apparaît, en zoomant, comme un mince trait pointillé gris, illisible — c'est la nature même de
   la micro-police. T4 « sous une forme » laisse voir la forme (rectangle décoratif), pas le texte.
10. **Métadonnées** : Chromium écrit le titre HTML et « Skia/PDF » ; elles sont réécrites de façon neutre et
   homogène (titre = nom du candidat fictif) pour ne pas créer d'indice trivial sain/piégé.
