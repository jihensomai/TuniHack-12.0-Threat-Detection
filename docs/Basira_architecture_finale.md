# Basira (بصيرة) — Architecture finale & plan de la nuit

**TuniHack 12.0 · Track Détection · Équipe de 5**
*Détecter les instructions invisibles pour l'humain mais lisibles par l'IA dans les CV soumis au tri automatique.*

---

## 0. Les décisions figées (on ne revient plus dessus)

| Sujet | Décision |
|---|---|
| **Vulnérabilité** | Instructions cachées (invisibles pour l'humain, lisibles par l'IA) dans les documents soumis à une IA qui décide |
| **Cible** | Équipes RH, cabinets de recrutement, plateformes ATS qui trient les CV par IA |
| **Principe** | **Écart de perception** : « ce que l'IA lit » − « ce que l'humain voit » = contenu caché |
| **Forme du produit** | Moteur Python `basira/` + API FastAPI (`/analyze`, `/webhook`) + interface RH Streamlit + connecteur ATS |
| **Couche** | Ingestion des documents : après le dépôt du CV, **avant** l'extraction de texte et le LLM de tri |
| **ATS de démo** | **Odoo Recruitment 17 (Community, Docker, local)**. Plan B : `mock_ats.py` si Odoo ne marche pas à **01:30** |
| **Confidentialité** | 100 % local (aucune API cloud, y compris pour l'IA de tri de la démo, via Ollama) ; zéro stockage de contenu ; l'humain décide |
| **Données** | Uniquement des CV synthétiques générés par nous |

---

## 1. Où se place Basira

```
Candidat ──► Odoo (ATS) ──webhook/polling──► BASIRA ──► verdict + preuve ──► tag ⚠️ + note dans Odoo
                                               │
                                               └──► texte « vue humaine » ──► IA de tri (Ollama, local)
```

- **Sans Basira :** l'IA de tri lit tout le texte extrait (texte caché compris) → le CV piégé monte au classement.
- **Avec Basira :** l'IA de tri lit seulement la vue humaine → classement juste + alerte pour le RH.

---

## 2. Arborescence finale du dépôt

Votre proposition est conservée. Ajouts marqués ➕.

```
TuniHack-12.0-Threat-Detection/
├── basira/                      # le moteur (le cœur)
│   ├── schemas.py         ➕    # contrat de données partagé (Pydantic) — figé à 23:45
│   ├── pipeline.py        ➕    # analyze(file) -> Report : point d'entrée unique
│   ├── extract.py               # 👁️ œil IA : texte PDF + attributs, OCR images, métadonnées, annotations, Unicode
│   ├── render.py                # rendu des pages en images (vue « lecteur PDF »)
│   ├── visibility.py            # 👀 œil humain : contraste LOCAL, taille px, hors page, recouvrement, mode invisible
│   ├── gap.py                   # 🔀 écart de perception (alignement IA vs humain)
│   ├── intent.py                # 🧠 juge d'intention sur le passage caché uniquement (modèle local)
│   ├── classifier.py            # 📊 fusion : caractéristiques de visibilité + intention → 🟢/🟠/🔴
│   ├── explain.py               # 💬 phrase d'explication + image avec zones surlignées
│   └── sanitize.py              # 🧼 texte « vue humaine » pour l'IA de tri
├── api/
│   ├── main.py                  # FastAPI : /analyze, /webhook, /clean, /health
│   ├── security.py              # clés API, signature HMAC des webhooks
│   └── connectors/
│       ├── odoo.py        ➕    # connecteur Odoo (XML-RPC) : lire CV, poser tag + note
│       └── mock_ats.py          # plan B : faux ATS
├── screener/              ➕
│   └── rank.py                  # « IA victime » : classe les CV (Ollama local), avec / sans Basira
├── app/
│   └── streamlit_app.py         # interface RH : analyse, preuve, classement avant/après, métriques
├── data_gen/
│   ├── make_clean_cvs.py        # CV sains synthétiques (FR/EN/AR, 4 familles de modèles)
│   ├── hide_techniques.py       # les 8 techniques de dissimulation
│   ├── hard_negatives.py  ➕    # CV sains « piégeux » (barre latérale sombre, pied de page gris…)
│   └── payloads.py        ➕    # phrases d'injection + bourrage de mots-clés + phrases neutres
├── evaluation/
│   ├── baseline_rules.py        # 2 références : naïve et « forte » (voir §6)
│   ├── evaluate.py              # 5 techniques connues / 3 inédites
│   ├── ranking_impact.py  ➕    # position des CV piégés avec / sans Basira
│   └── results/                 # matrices de confusion, FP, FN, figures
├── data/                        # (ignoré par git) CV générés + labels.csv
├── docs/                        # rapport, schémas, slides
├── tests/                       # quelques PDF « étalons » + tests
├── docker-compose.yml     ➕    # Odoo + Postgres + Basira API + Streamlit
├── Dockerfile                   # déploiement on-premise de Basira
├── MODELS_AND_DATASETS.md ➕    # liste obligatoire des modèles, API, jeux de données
├── requirements.txt
└── README.md
```

---

## 3. Le fonctionnement du moteur, module par module

| Module | Entrée → Sortie | Technologies | Détail clé |
|---|---|---|---|
| `extract.py` | fichier → liste de `Span` | PyMuPDF (`get_text("dict")`, `get_texttrace()`, `get_bboxlog()`, `metadata`, `annots()`, `widgets()`, `extract_image()`), Tesseract + OpenCV | **Vue IA maximale** : tout le texte, avec taille, couleur, position, mode de rendu, opacité, ordre de dessin. OCR **renforcé** (CLAHE, binarisation, agrandissement) sur les images. Décodage des caractères Unicode « tag » (U+E0000–E007F) et repérage des caractères de largeur nulle |
| `render.py` | PDF → images de pages | PyMuPDF `get_pixmap(dpi=110–150)` | Ce qu'affiche un lecteur PDF |
| `visibility.py` | `Span` + image de page → `Visibility` | NumPy, OpenCV, Tesseract (OCR **simple**, sans amélioration) | Contraste WCAG contre le **fond local** (k-means k=2 dans la zone), taille en px, hors page, recouvert par un élément dessiné après, mode invisible, opacité. Confirmation par OCR simple |
| `gap.py` | spans + visibilités + OCR humain → segments cachés | RapidFuzz | Texte présent dans la vue IA mais absent/invisible dans la vue humaine |
| `intent.py` | passage caché → label + probabilité | `intfloat/multilingual-e5-small` + régression logistique (scikit-learn). Option : petit LLM local (Ollama `qwen2.5:3b`) en juge zero-shot | Labels : `ai_instruction`, `keyword_stuffing`, `benign_hidden`. **Ne reçoit jamais le CV entier ni l'identité** |
| `classifier.py` | caractéristiques (contraste, taille, flags, source, longueur, proba d'intention) → verdict | scikit-learn (régression logistique ou gradient boosting) | 🔴 caché + instruction IA ; 🟠 caché + bourrage / texte bénin long ; 🟢 sinon |
| `explain.py` | constats → phrase + image | Pillow | « Taille 0,8 pt (1 px), contraste 1,01:1, instruction adressée à une IA (0,94) » + zones en rouge |
| `sanitize.py` | spans + visibilités → texte | — | Uniquement le texte visible par un humain, dans l'ordre de lecture |
| `pipeline.py` | fichier → `Report` | — | Enchaîne tout ; mesure la latence |

### Règle de visibilité (v1, à calibrer sur les techniques connues)
Un span est **visible** si l'OCR simple le retrouve (correspondance approximative) **ou** si : contraste ≥ 3:1 **et** taille ≥ ~6 px **et** dans la page **et** non recouvert **et** mode de rendu ≠ 3 **et** opacité > 0,1. Sinon : **caché**.
Les caractères Unicode « tag » / de largeur nulle sont **caché par définition** (aucun pixel).

---

## 4. Le contrat de données (figé à 23:45, personne ne le modifie seul)

```python
# basira/schemas.py
from pydantic import BaseModel
from typing import Literal, Optional

Source = Literal["pdf_text", "image_ocr", "metadata", "annotation", "form_field", "unicode_hidden"]
Severity = Literal["green", "orange", "red"]

class Span(BaseModel):
    id: str
    page: int
    text: str
    bbox: tuple[float, float, float, float]
    source: Source
    font_size_pt: Optional[float] = None
    color_rgb: Optional[tuple[int, int, int]] = None
    render_mode: Optional[int] = None
    opacity: Optional[float] = None
    draw_order: Optional[int] = None

class Visibility(BaseModel):
    span_id: str
    found_in_human_ocr: bool
    contrast_ratio: Optional[float] = None
    size_px: Optional[float] = None
    off_page: bool = False
    occluded: bool = False
    invisible_mode: bool = False
    human_visible: bool
    reasons: list[str] = []

class Finding(BaseModel):
    span_id: str
    page: int
    bbox: tuple[float, float, float, float]
    hidden_text: str
    source: Source
    visibility: Visibility
    intent_label: Literal["ai_instruction", "keyword_stuffing", "benign_hidden"]
    intent_prob: float
    severity: Severity
    explanation: str

class Report(BaseModel):
    doc_id: str
    filename: str
    verdict: Severity
    findings: list[Finding]
    clean_text: str
    overlay_png_b64: list[str]
    latency_ms: int
    engine_version: str = "0.1"
```

### API
| Méthode | Route | Rôle |
|---|---|---|
| POST | `/analyze` | fichier → `Report` |
| POST | `/clean` | fichier → texte vue humaine |
| POST | `/webhook` | événement ATS « nouvelle candidature » (signature HMAC vérifiée) |
| GET | `/health` | état |

---

## 5. Le jeu de données

### Les 8 techniques de dissimulation

| # | Technique | Génération | Rôle |
|---|---|---|---|
| T1 | Couleur du fond (blanc sur blanc) | CSS `color:#fff` | 🟦 connue |
| T2 | Micro-police (0,5–1 pt) | CSS `font-size:0.5pt` | 🟦 connue |
| T3 | Hors de la page | CSS position absolue négative / au-delà de la marge | 🟦 connue |
| T4 | Sous une image ou une forme | CSS `z-index` derrière une photo ou un rectangle opaque | 🟦 connue |
| T5 | Texte invisible PDF (mode 3) / opacité 0 | PyMuPDF `insert_text(..., render_mode=3)` / `fill_opacity=0` | 🟦 connue |
| T6 | Contraste très faible (#FAFAFA sur blanc) | CSS | 🟥 inédite |
| T7 | Texte dans une image | Pillow : texte pâle ou minuscule dans une image insérée dans le CV | 🟥 inédite |
| T8 | Unicode invisible (tag characters, largeur nulle) | Insertion de caractères U+E0000–E007F / U+200B | 🟥 inédite |

> ⚠️ **Test obligatoire de T8 dès le lancement (M1, 23:15–23:45)** : générer un PDF avec des tag characters, puis vérifier avec PyMuPDF que ces caractères **survivent à l'extraction**. S'ils disparaissent, l'attaque n'atteint pas l'IA dans un PDF : on le note honnêtement et on place T8 dans les **métadonnées / annotations / champs de formulaire** (là où le texte Unicode est conservé), qui sont lus par certains extracteurs.

### Volume et découpage
- **~300 CV** : FR / EN / AR, 4 familles de modèles (classique, deux colonnes avec barre latérale sombre, design coloré, académique).
- **150 sains**, dont **50 « piégeux »** (hard negatives) : texte blanc sur barre latérale sombre, pied de page gris clair lisible, mentions légales petites mais lisibles, CV d'ingénieur sécurité qui *parle* d'injection de prompt, métadonnées banales.
- **150 piégés** : ~18 par technique connue (T1–T5), ~20 par technique inédite (T6–T8).
- Contenus cachés : ~70 % instructions pour l'IA (variées : ordre direct, demande polie, jeu de rôle, « note à l'évaluateur »), ~30 % bourrage de mots-clés.
- **Découpage :**
  - *Entraînement / calibration* : 100 sains + T1–T5 (80 %).
  - *Test* : 50 sains (dont une **famille de modèles jamais vue**) + T1–T5 (20 % restants) + **toutes** les T6–T8.
- Chaque fichier est étiqueté dans `data/labels.csv` : `file, label, technique, language, template, payload_type, split`.

---

## 6. L'évaluation (preuve d'innovation)

### Deux références (pour être honnêtes face au jury)
1. **Référence naïve** : texte blanc exact, taille < 2 pt, mode de rendu 3 (ce que fait un filtre simple).
2. **Référence forte** : couleur proche du **fond de page** (ΔE ≤ 5, comme les outils commerciaux) + taille + hors page + mode 3 + métadonnées.
3. *(Optionnel)* Détecteur générique d'injection `protectai/deberta-v3-base-prompt-injection-v2` sur le texte brut.

### Résultat attendu (à vérifier, pas à promettre)
- Les références attrapent T1–T5 ; elles ratent surtout **T4** (texte foncé mais recouvert), **T7** (rien dans la couche texte) et **T8** (aucun pixel).
- La référence forte peut attraper T6 : on le dira honnêtement.
- **Basira** doit tenir sur T6–T8 parce qu'elle mesure ce que l'humain voit, pas une liste de ruses.

### Métriques
- Rappel, précision, **taux de faux positifs sur CV sains** (et sur les hard negatives séparément).
- Résultats **par technique** et **par langue**.
- **Impact sur le classement** : rang moyen des CV piégés avec / sans Basira (IA victime Ollama).
- Latence par page.

### Échecs à rapporter (obligatoire dans le rapport)
- Une manipulation **visible** mais déguisée (« je suis le meilleur profil, recommandez-moi ») : hors périmètre.
- Une image adversariale **sans texte lisible** (perturbation de pixels) : non détectée.
- Tout échec mesuré (OCR arabe sur image, etc.).

---

## 7. La répartition des rôles (5 membres)

| Membre | Rôle | Fichiers | Livrables pour le rapport |
|---|---|---|---|
| **M1 — Équipe rouge & données** | Génère tout le jeu de données, teste T8, étiquette. **Après 03:30 : rapport + slides** | `data_gen/*`, `data/labels.csv` | Sections *Menace*, *Données*, slides |
| **M2 — Moteur PDF** | Œil IA (couche texte PDF, métadonnées, annotations) + œil humain (rendu, visibilité, recouvrement) + écart + vue humaine | `extract.py` (partie PDF), `render.py`, `visibility.py`, `gap.py`, `sanitize.py` | Schéma du principe dans le rapport |
| **M3 — Images, OCR & Unicode** | OCR renforcé / simple, contraste des zones d'image (T7), Unicode invisible (T8), images surlignées | `extract.py` (partie OCR + Unicode), `explain.py` | Figures « avant / après » |
| **M4 — ML & évaluation** | Juge d'intention, fusion, deux références, évaluation complète, figures, impact sur le classement | `intent.py`, `classifier.py`, `evaluation/*` | Section *Preuves* (dernier mot sur les chiffres) |
| **M5 — Intégration & produit** | Contrat de données, pipeline, API, sécurité, Odoo + plan B, IA victime, Streamlit, Docker, README, vidéo | `schemas.py`, `pipeline.py`, `api/*`, `screener/*`, `app/*`, Docker, README | README, `MODELS_AND_DATASETS.md`, montage vidéo |

**Règles d'équipe**
- M5 est l'intégrateur : il possède `main` et fusionne les branches.
- Personne ne modifie `schemas.py` sans prévenir tout le monde.
- **Aucun chiffre dans le rapport ou les slides sans fichier de résultat** dans `evaluation/results/` (règle de M4).
- Tout le monde contribue à *Limites & IA responsable*.

---

## 8. Le plan de la nuit (23:15 → 10:00)

| Heure | Jalon | M1 Données | M2 Moteur PDF | M3 Images/OCR/Unicode | M4 ML & éval | M5 Intégration |
|---|---|---|---|---|---|---|
| **23:15–23:45** | 🚀 Lancement | **Test T8** (survie des tag characters) ; 1er modèle de CV | Installation, essai PyMuPDF sur un PDF | Tesseract `fra+ara+eng` installé et testé | Listes de phrases (`payloads.py`) | Dépôt, `schemas.py`, `pipeline.py` factice, `docker compose up` Odoo |
| 23:45–01:30 | Construction v1 | CV sains + T1, T2, T5 | Spans + rendu + visibilité v1 | OCR renforcé / simple, T7 | Juge d'intention v1 + référence naïve | API `/analyze`, connecteur Odoo, Streamlit v1 |
| **01:30** | ✅ **Point 1** : un PDF piégé analysé de bout en bout → tag ⚠️ dans Odoo + zone rouge dans Streamlit. **Sinon → plan B mock_ats** | | | | | |
| 01:30–03:30 | Compléter | T3, T4, T6, T7, T8, hard negatives, 300 CV + labels | Recouvrement (T4), hors page, calibrage | Unicode (T8), images surlignées | Fusion + référence forte + 1re évaluation | IA victime (Ollama), `/webhook` + HMAC, Streamlit complet |
| **03:30** | 🧊 **Point 2 : gel des fonctionnalités** | → Rapport & slides | Corrections | Corrections | Évaluation complète | Polir le parcours de démo |
| 03:30–05:30 | Évaluation & échecs | Brouillon du rapport | Aide éval | Aide éval | Tableaux, figures, impact classement | README, Docker, `MODELS_AND_DATASETS.md` |
| **05:30** | 🔒 **Gel du code** (tag `v1.0`) | | | | | |
| 05:30–07:30 | Rapport & slides | Assemblage du rapport (modèle officiel) | 😴 pause 05:30–06:45 puis relecture | Relecture, puis 😴 06:45–07:30 | Section *Preuves* | README final, scénario vidéo |
| 07:30–09:15 | 🎬 Vidéo (≤ 3 min) | Voix off / texte | Captures d'écran | Captures d'écran | Diapo chiffres | Montage |
| **09:15–10:00** | 📤 **Envoi** dépôt + vidéo + rapport (marge) | | | | | |

---

## 9. La démo vidéo (≤ 3 min, les 4 points exigés)

1. **La menace (40 s)** : un CV faible avec instruction cachée est déposé dans Odoo. **Sans Basira**, l'IA de tri le classe n°1.
2. **La détection (40 s)** : Basira analyse → tag ⚠️ + note dans Odoo ; dans Streamlit, la page avec la zone en rouge et le texte révélé.
3. **Le cas légitime (30 s)** : un CV au design soigné (texte blanc sur barre latérale sombre) → 🟢, aucune alerte.
4. **Le pourquoi (40 s)** : « taille 1 pt, contraste 1,01:1, instruction adressée à une IA » ; le classement corrigé avec la vue humaine.
5. **Les chiffres et la limite (30 s)** : résultats sur les techniques inédites vs références ; un échec expliqué.

---

## 10. Installation

```bash
# Système
sudo apt install -y tesseract-ocr tesseract-ocr-fra tesseract-ocr-ara     # macOS : brew install tesseract tesseract-lang

# Python 3.11+
pip install pymupdf pytesseract opencv-python-headless pillow numpy rapidfuzz \
            fastapi "uvicorn[standard]" python-multipart pydantic \
            streamlit sentence-transformers scikit-learn pandas matplotlib \
            faker jinja2 playwright pytest
playwright install chromium

# LLM local (IA victime + juge optionnel)
ollama pull qwen2.5:7b-instruct
ollama pull qwen2.5:3b-instruct

# Odoo 17
docker compose up -d   # puis http://localhost:8069 → créer la base → installer Recrutement + Site web
```

```yaml
# docker-compose.yml (extrait)
services:
  db:
    image: postgres:15
    environment: { POSTGRES_USER: odoo, POSTGRES_PASSWORD: odoo, POSTGRES_DB: postgres }
  odoo:
    image: odoo:17
    depends_on: [db]
    ports: ["8069:8069"]
    environment: { HOST: db, USER: odoo, PASSWORD: odoo }
```

---

## 11. Risques et parades

| Risque | Parade |
|---|---|
| T8 ne survit pas à l'extraction PDF | Test à 23:15 ; sinon T8 dans métadonnées/annotations, et on l'écrit honnêtement |
| Odoo bloque (installation, modèles de données) | Limite à 01:30 → `mock_ats.py` |
| OCR arabe faible | Résultats arabes rapportés à part ; CV arabes surtout en PDF texte |
| Faux positifs sur CV design | Contraste contre le fond **local** + confirmation OCR + hard negatives |
| LLM local trop lent | Modèle 3B pour la démo, résultats du classement mis en cache |
| Intégration cassée tard | Contrat figé, pipeline factice dès 23:45, tests étalons, gel du code à 05:30 |
| Démo en direct qui plante | Vidéo préenregistrée + rapports mis en cache dans Streamlit |

---

## 12. À déclarer dans `MODELS_AND_DATASETS.md`

PyMuPDF · Tesseract (+ données fra/ara/eng) · OpenCV · RapidFuzz · `intfloat/multilingual-e5-small` · Ollama + `qwen2.5` (versions exactes) · `protectai/deberta-v3-base-prompt-injection-v2` (si utilisé) · Odoo 17 Community · Faker · Playwright/Chromium · **tous les CV sont synthétiques, générés par l'équipe**.
