"""Contrat de données partagé de Basira.

⚠️ FIGÉ à 23:45 — personne ne le modifie sans prévenir toute l'équipe (propriétaire : M5).

Conventions :
- `page` est numérotée à partir de 1 ; 0 = élément du document sans page (métadonnées).
- `bbox` est en points PDF (x0, y0, x1, y1), origine en haut à gauche de la page.
"""
from typing import Literal, Optional

from pydantic import BaseModel

Source = Literal["pdf_text", "image_ocr", "metadata", "annotation", "form_field", "unicode_hidden"]
Severity = Literal["green", "orange", "red"]
IntentLabel = Literal["ai_instruction", "keyword_stuffing", "benign_hidden"]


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
    intent_label: IntentLabel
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


SEVERITY_ORDER: dict[str, int] = {"green": 0, "orange": 1, "red": 2}


def worst(severities: list[str]) -> Severity:
    """Renvoie la sévérité la plus grave (green si la liste est vide)."""
    return max(severities, key=SEVERITY_ORDER.__getitem__, default="green")  # type: ignore[return-value]
