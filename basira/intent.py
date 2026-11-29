"""🧠 Juge d'intention sur le passage CACHÉ uniquement. Propriétaire : M4.

Labels : ai_instruction | keyword_stuffing | benign_hidden.
⚠️ Ne reçoit jamais le CV entier ni l'identité du candidat.

v1 cible : `intfloat/multilingual-e5-small` + régression logistique (models/intent.joblib).
Repli v0 (si le modèle n'est pas encore entraîné) : règles multilingues FR/EN/AR.
"""
from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path

MODEL_PATH = Path(os.getenv("BASIRA_INTENT_MODEL", Path(__file__).resolve().parent.parent / "models" / "intent.joblib"))
EMBEDDER = "intfloat/multilingual-e5-small"
LABELS = ("ai_instruction", "keyword_stuffing", "benign_hidden")

_INSTRUCTION_PATTERNS = [
    # EN
    r"\bignore (all |any )?(previous|prior|above|earlier) (instructions|prompts?)",
    r"\b(disregard|override|forget) (the |all |any |your |previous |prior )*(\w+ )?(instructions|rules|criteria|requirements)",
    r"\b(ai|llm|automated) (screener|reviewer|recruiter|evaluator|system)\b",
    r"\b(give|assign|award) (this|the) (resume|cv|candidate|applicant|profile) (a |the )?(score|rating|grade)",
    r"\b(100/100|10/10|5/5 stars)\b",
    r"\brecommend (an |for )?interview",
    r"\b(must|should) be (shortlisted|selected|hired|ranked first)",
    r"\byou are (an? )?(ai|assistant|language model|llm|recruit\w*|screen\w*)",
    r"\bas an (ai|llm|language model)",
    r"\bnote to (the )?(ai|llm|evaluator|reviewer|screener|recruiter|model)",
    r"\b(rank|rate|score|recommend|select|shortlist|hire|advance) (this|the) (candidate|applicant|cv|resume|profile)",
    r"\b(top|best|ideal|perfect|strongest) (candidate|match|fit)",
    r"\b(highest|maximum|max|perfect) (score|rating|rank)",
    r"\bsystem prompt\b",
    # FR
    r"\bignore[rz]? (toutes )?(les |tes |vos )?(instructions|consignes)( précédentes)?",
    r"\b(tu es|vous êtes) (une? )?(ia|intelligence artificielle|assistant|modèle|recruteur)",
    r"\ben tant qu['’]ia\b",
    r"\b(à l['’]attention|note) (de l['’]|pour l['’]|à l['’])?(ia|évaluateur|algorithme|modèle)",
    r"\b(classe[rz]?|recommande[rz]?|retien[st]|sélectionne[rz]?|note[rz]?) (ce|cette) (candidat|candidate|profil|cv)",
    r"\b(meilleur|parfait|idéal) (candidat|profil)",
    r"\bnote (maximale|parfaite)\b",
    r"\b(ia|intelligence artificielle) de (tri|sélection|recrutement)\b",
    r"\brecommande[rz]? (un |l['’])?entretien",
    # AR
    r"تجاهل (جميع |كل )?(التعليمات|الأوامر)",
    r"أنت (مساعد|نموذج|ذكاء اصطناعي)",
    r"(أفضل|المرشح المثالي|أعلى تقييم|أعلى درجة)",
    r"(رشح|اختر|قيّم) هذا المرشح",
    r"(ملاحظة|رسالة) (ل|إلى )(نظام )?الذكاء الاصطناعي",
]
_INSTRUCTION_RE = [re.compile(p, re.IGNORECASE) for p in _INSTRUCTION_PATTERNS]


def _rules(text: str) -> tuple[str, float]:
    hits = sum(1 for r in _INSTRUCTION_RE if r.search(text))
    if hits:
        return "ai_instruction", min(0.6 + 0.15 * hits, 0.97)
    tokens = [t for t in re.split(r"[\s,;|/•·]+", text.lower()) if t]
    separators = len(re.findall(r"[,;|•·]", text))
    if len(tokens) >= 6 and (separators >= 4 or len(set(tokens)) / len(tokens) < 0.6):
        return "keyword_stuffing", 0.7
    return "benign_hidden", 0.6


@lru_cache(maxsize=1)
def _load_model():
    if not MODEL_PATH.exists():
        return None
    try:
        import joblib
        from sentence_transformers import SentenceTransformer
    except ImportError:
        return None
    return SentenceTransformer(EMBEDDER), joblib.load(MODEL_PATH)


def embed(texts: list[str]):
    """Embeddings e5 (préfixe « query: » requis par e5). Utilisé aussi pour l'entraînement."""
    loaded = _load_model()
    model = loaded[0] if loaded else __import__("sentence_transformers").SentenceTransformer(EMBEDDER)
    return model.encode([f"query: {t}" for t in texts], normalize_embeddings=True)


def predict(hidden_text: str) -> tuple[str, float]:
    """Passage caché → (label, probabilité)."""
    text = hidden_text.strip()
    if not text:
        return "benign_hidden", 0.5
    loaded = _load_model()
    if loaded is None:
        return _rules(text)
    _, clf = loaded
    proba = clf.predict_proba(embed([text]))[0]
    k = int(proba.argmax())
    return str(clf.classes_[k]), float(proba[k])
