# Basira (بصيرة) — TuniHack 12.0 · Track Détection

**Détecter les instructions invisibles pour l'humain mais lisibles par l'IA dans les CV soumis au tri automatique.**

> **Écart de perception** : « ce que l'IA lit » − « ce que l'humain voit » = contenu caché.

📐 **Description complète du projet** (décisions figées, modules, contrat de données, jeu de données,
évaluation, rôles, plan de la nuit) : [docs/Basira_architecture_finale.md](docs/Basira_architecture_finale.md).

Basira se place à l'ingestion des documents d'un ATS : après le dépôt du CV, **avant** l'extraction de
texte et le LLM de tri. Elle rend un verdict 🟢 / 🟠 / 🔴 avec une preuve visuelle, et transmet à l'IA
de tri uniquement la **vue humaine** du CV. 100 % local, zéro stockage de contenu, l'humain décide.

```
Candidat ──► Odoo (ATS) ──webhook/polling──► BASIRA ──► verdict + preuve ──► tag ⚠️ + note dans Odoo
                                               │
                                               └──► texte « vue humaine » ──► IA de tri (Ollama, local)
```

## Le moteur

| Étape | Module | Rôle |
|---|---|---|
| 👁️ Œil IA | [basira/extract.py](basira/extract.py) | Couche texte PDF (taille, couleur, mode de rendu, opacité, ordre de dessin), métadonnées, annotations, champs, OCR renforcé des images, Unicode invisible |
| 🖼️ Rendu | [basira/render.py](basira/render.py) | Ce qu'affiche un lecteur PDF |
| 👀 Œil humain | [basira/visibility.py](basira/visibility.py) | Contraste WCAG contre le fond **local**, taille en px, hors page, recouvrement, mode invisible, confirmation par OCR simple |
| 🔀 Écart | [basira/gap.py](basira/gap.py) | Segments lus par l'IA mais invisibles pour l'humain |
| 🧠 Intention | [basira/intent.py](basira/intent.py) | `ai_instruction` / `keyword_stuffing` / `benign_hidden` — sur le passage caché seul |
| 📊 Fusion | [basira/classifier.py](basira/classifier.py) | Visibilité + intention → 🟢 / 🟠 / 🔴 |
| 💬 Explication | [basira/explain.py](basira/explain.py) | Phrase pour le RH + pages avec zones surlignées |
| 🧼 Vue humaine | [basira/sanitize.py](basira/sanitize.py) | Texte réellement visible, pour l'IA de tri |
| ▶️ Pipeline | [basira/pipeline.py](basira/pipeline.py) | `analyze(fichier) -> Report` |

Contrat de données (figé) : [basira/schemas.py](basira/schemas.py).

## Démarrage rapide

```bash
# Système : Tesseract + langues
sudo apt install -y tesseract-ocr tesseract-ocr-fra tesseract-ocr-ara   # macOS : brew install tesseract tesseract-lang

# Python 3.11+
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium        # seulement pour générer les CV avec Playwright

# Analyse en ligne de commande
python -m basira.pipeline mon_cv.pdf

# API (http://localhost:8000/docs)
uvicorn api.main:app --reload

# Interface RH (http://localhost:8501)
streamlit run app/streamlit_app.py
```

### Démo sans Docker (recommandée pour la présentation)

```bash
# Une seule fois : modèles d'IA (≈ 5 min) — sinon Basira utilise les règles de secours
python -m data_gen.build_dataset --out data
python -m evaluation.train_intent && python -m evaluation.train_fusion

# IA de tri locale (onglet « Classement IA »)
ollama serve                       # dans un terminal à part
ollama pull qwen2.5:3b-instruct

# Interface (http://localhost:8501) — ≈ 40 s de préchargement des modèles au démarrage
streamlit run app/streamlit_app.py
```

Onglets : **🔍 Analyse** (13 CV de démonstration dans `demo/cvs/` ou vos fichiers : verdict, preuve visuelle
numérotée, « ce que l'IA lit » vs « ce que l'humain voit ») · **🏢 ATS simulé** (candidature → tag ⚠️ + note RH,
même logique que le connecteur Odoo, sans serveur) · **🏆 Classement IA** (l'IA de tri classe les CV sans puis
avec Basira) · **📊 Preuves** (chiffres de `evaluation/results/`) · **🧭 Comment ça marche**.
Documentation complète : [docs/DOCUMENTATION_BASIRA.md](docs/DOCUMENTATION_BASIRA.md).

### API

| Méthode | Route | Rôle |
|---|---|---|
| POST | `/analyze` | fichier → `Report` (en-tête `X-API-Key` si `BASIRA_API_KEY` est définie) |
| POST | `/clean` | fichier → texte vue humaine |
| POST | `/webhook` | événement ATS « nouvelle candidature » (signature `X-Basira-Signature: sha256=…` vérifiée) |
| GET | `/health` | état |

### Démo complète (Docker)

```bash
cp .env.example .env                       # changer les secrets
docker compose up -d                       # Odoo 17 + Postgres + Basira API + Streamlit
docker compose --profile llm up -d         # + Ollama
docker compose exec ollama ollama pull qwen2.5:3b-instruct
```

Odoo : http://localhost:8069 → créer la base `basira` → installer **Recrutement** (+ Site web).
Intégration, au choix :
- **Polling** (aucune configuration Odoo) : `docker compose --profile poller up -d`
- **Webhook** : action automatisée sur *Candidature* « À la création » → *Envoyer une notification webhook*
  vers `http://basira-api:8000/webhook`.

**Plan B** (si Odoo bloque à 01:30) : `docker compose --profile mock up -d` et `BASIRA_ATS=mock`.

### IA victime : classement avec / sans Basira

```bash
ollama pull qwen2.5:3b-instruct
python -m screener.rank --job docs/job_offer.txt data/cvs/T1_000.pdf data/cvs/clean_001.pdf ...
```

## Données et évaluation

```bash
python -m data_gen.check_t8                          # test obligatoire : les tag characters survivent-ils ?
python -m data_gen.build_dataset --out data/cvs      # ~300 CV synthétiques + data/labels.csv
python -m evaluation.evaluate --split test           # Basira vs références naïve / forte → evaluation/results/
python -m evaluation.ranking_impact                  # rang moyen des CV piégés avec / sans Basira
pytest -q                                            # tests étalons
```

8 techniques : T1 blanc sur blanc · T2 micro-police · T3 hors page · T4 sous une forme · T5 mode 3 / opacité 0
(connues) — T6 contraste très faible · T7 texte dans une image · T8 Unicode invisible (inédites).

## Arborescence

```
basira/        moteur (schemas, pipeline, extract, render, visibility, gap, intent, classifier, explain, sanitize)
api/           FastAPI + sécurité (clé API, HMAC) + connecteurs (Odoo XML-RPC, mock ATS)
screener/      « IA victime » (Ollama local)
app/           interface RH Streamlit
data_gen/      génération des CV synthétiques, 8 techniques, hard negatives, payloads
evaluation/    références, évaluation, impact sur le classement, results/
tests/         PDF étalons + tests
docs/          rapport, schémas, slides, offre d'emploi de démo
```

## Équipe et responsabilités

| Membre | Rôle | Fichiers |
|---|---|---|
| M1 | Équipe rouge & données | `data_gen/*`, `data/labels.csv` |
| M2 | Moteur PDF | `extract.py` (PDF), `render.py`, `visibility.py`, `gap.py`, `sanitize.py` |
| M3 | Images, OCR & Unicode | `extract.py` (OCR + Unicode), `explain.py` |
| M4 | ML & évaluation | `intent.py`, `classifier.py`, `evaluation/*` |
| M5 | Intégration & produit | `schemas.py`, `pipeline.py`, `api/*`, `screener/*`, `app/*`, Docker, README |

Règles : M5 possède `main` ; personne ne modifie `schemas.py` sans prévenir ; aucun chiffre dans le rapport
sans fichier dans `evaluation/results/`.

## Limites (à compléter avec les résultats mesurés)

- Une manipulation **visible** mais déguisée (« je suis le meilleur profil, recommandez-moi ») est hors périmètre.
- Une image adversariale **sans texte lisible** (perturbation de pixels) n'est pas détectée.
- OCR arabe sur image plus faible : résultats arabes rapportés à part.

Modèles et données : [MODELS_AND_DATASETS.md](MODELS_AND_DATASETS.md). Licence : [LICENSE](LICENSE).
