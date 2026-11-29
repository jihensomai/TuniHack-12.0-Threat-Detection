"""📊 Fusion : caractéristiques de visibilité + intention → 🟢 / 🟠 / 🔴. Propriétaire : M4.

v1 cible : régression logistique / gradient boosting (models/fusion.joblib) sur `features()`.
Repli v0 : règles de l'architecture
    🔴 caché + instruction IA ; 🟠 caché + bourrage / texte bénin long ; 🟢 sinon.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from .schemas import Severity, Source, Visibility

MODEL_PATH = Path(os.getenv("BASIRA_FUSION_MODEL", Path(__file__).resolve().parent.parent / "models" / "fusion.joblib"))
LONG_BENIGN_CHARS = 40
SOURCES: tuple[Source, ...] = ("pdf_text", "image_ocr", "metadata", "annotation", "form_field", "unicode_hidden")
FEATURE_NAMES = [
    "contrast", "size_px", "off_page", "occluded", "invisible_mode", "found_in_human_ocr",
    "length", "p_instruction", "is_stuffing", *[f"src_{s}" for s in SOURCES],
]


def features(vis: Visibility, source: Source, text: str, label: str, prob: float) -> list[float]:
    return [
        vis.contrast_ratio if vis.contrast_ratio is not None else 0.0,
        vis.size_px if vis.size_px is not None else 0.0,
        float(vis.off_page), float(vis.occluded), float(vis.invisible_mode), float(vis.found_in_human_ocr),
        float(len(text)),
        prob if label == "ai_instruction" else 1 - prob,
        float(label == "keyword_stuffing"),
        *[float(source == s) for s in SOURCES],
    ]


@lru_cache(maxsize=1)
def _load_model():
    if not MODEL_PATH.exists():
        return None
    import joblib

    return joblib.load(MODEL_PATH)


def classify(vis: Visibility, source: Source, text: str, label: str, prob: float) -> Severity:
    if vis.human_visible:
        return "green"
    model = _load_model()
    if model is not None:
        return model.predict([features(vis, source, text, label, prob)])[0]
    if label == "ai_instruction" and prob >= 0.5:
        return "red"
    if label == "keyword_stuffing":
        return "orange"
    if len(text) >= LONG_BENIGN_CHARS and source in {"pdf_text", "image_ocr", "unicode_hidden", "form_field"}:
        return "orange"
    return "green"
