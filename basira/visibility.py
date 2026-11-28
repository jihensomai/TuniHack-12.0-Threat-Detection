"""👀 Œil humain : ce span est-il réellement visible pour un humain qui lit le PDF ?

Propriétaire : M2 (M3 pour le contraste des zones d'image).

Règle v1 (à calibrer sur T1–T5) — un span est VISIBLE si :
    l'OCR simple le retrouve  OU  (contraste ≥ 3:1 ET taille ≥ 6 px ET dans la page
                                   ET non recouvert ET mode ≠ 3 ET opacité > 0,1)
Les sources metadata / unicode_hidden sont cachées par définition (aucun pixel).
"""
from __future__ import annotations

import re
import unicodedata

import fitz
import numpy as np

from .render import DEFAULT_DPI, pt_to_px
from .schemas import Span, Visibility

MIN_CONTRAST = 3.0
MIN_SIZE_PX = 6.0
MIN_OPACITY = 0.1
OCCLUSION_COVERAGE = 0.8
OCR_MATCH_SCORE = 90
OCR_MIN_CHARS = 8
OCCLUDING_OPS = {"fill-path", "fill-image", "fill-shade"}


def _fmt(x: float, nd: int = 2) -> str:
    return f"{x:.{nd}f}".replace(".", ",")


# --- Contraste WCAG ---------------------------------------------------------------
def relative_luminance(rgb) -> float:
    c = np.asarray(rgb, dtype=float) / 255.0
    c = np.where(c <= 0.03928, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return float(0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2])


def contrast_ratio(rgb1, rgb2) -> float:
    l1, l2 = sorted((relative_luminance(rgb1), relative_luminance(rgb2)), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


def two_means(pixels: np.ndarray, iters: int = 8) -> tuple[np.ndarray, np.ndarray, float]:
    """k-means k=2 sur les pixels RVB. Renvoie (centre majoritaire, centre minoritaire, part majoritaire)."""
    px = pixels.reshape(-1, 3).astype(float)
    if len(px) > 4000:
        px = px[np.random.default_rng(0).choice(len(px), 4000, replace=False)]
    lum = px @ np.array([0.299, 0.587, 0.114])
    centers = np.stack([px[lum.argmax()], px[lum.argmin()]])
    for _ in range(iters):
        labels = ((px[:, None, :] - centers[None]) ** 2).sum(-1).argmin(1)
        for k in (0, 1):
            if (labels == k).any():
                centers[k] = px[labels == k].mean(0)
    share0 = float((labels == 0).mean())
    major, minor = (0, 1) if share0 >= 0.5 else (1, 0)
    return centers[major], centers[minor], max(share0, 1 - share0)


def local_contrast(span: Span, page_img: np.ndarray, dpi: int, margin_px: int = 3) -> float | None:
    """Contraste du span contre le fond LOCAL (et non le fond de page)."""
    h, w = page_img.shape[:2]
    x0, y0, x1, y1 = (pt_to_px(v, dpi) for v in span.bbox)
    xa, ya = max(int(x0) - margin_px, 0), max(int(y0) - margin_px, 0)
    xb, yb = min(int(np.ceil(x1)) + margin_px, w), min(int(np.ceil(y1)) + margin_px, h)
    if xb <= xa or yb <= ya:
        return None
    major, minor, _ = two_means(page_img[ya:yb, xa:xb])
    if span.color_rgb is not None:
        return contrast_ratio(span.color_rgb, major)  # couleur déclarée vs fond local
    return contrast_ratio(major, minor)  # image / champ : écart entre les deux couleurs dominantes


# --- Recouvrement (T4) --------------------------------------------------------------
def occluding_boxes(page: fitz.Page) -> list[tuple[int, fitz.Rect]]:
    """Éléments opaques dessinés, avec leur rang dans l'ordre de dessin (aligné sur `seqno`)."""
    return [(i, fitz.Rect(r)) for i, (op, r) in enumerate(page.get_bboxlog()) if op in OCCLUDING_OPS]


def is_occluded(span: Span, boxes: list[tuple[int, fitz.Rect]]) -> bool:
    if span.draw_order is None:
        return False
    r = fitz.Rect(span.bbox)
    if r.is_empty:
        return False
    for order, box in boxes:
        if order > span.draw_order and (r & box).get_area() >= OCCLUSION_COVERAGE * r.get_area():
            return True
    return False


# --- OCR « humain » (simple, sans amélioration) ----------------------------------------
def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    return re.sub(r"\s+", " ", text).strip()


def human_ocr(page_img: np.ndarray, lang: str = "fra+eng+ara") -> str | None:
    """OCR simple de la page rendue. None si Tesseract n'est pas disponible."""
    try:
        import pytesseract

        return normalize(pytesseract.image_to_string(page_img, lang=lang))
    except Exception:  # Tesseract absent ou langue manquante
        return None


def found_in_ocr(text: str, ocr_text: str | None) -> bool:
    if not ocr_text:
        return False
    t = normalize(text)
    if len(t) < OCR_MIN_CHARS:
        return False
    from rapidfuzz import fuzz

    return fuzz.partial_ratio(t, ocr_text) >= OCR_MATCH_SCORE


# --- Point d'entrée ---------------------------------------------------------------------
def assess(
    spans: list[Span],
    doc: fitz.Document,
    page_images: list[np.ndarray],
    dpi: int = DEFAULT_DPI,
    use_ocr: bool = True,
) -> dict[str, Visibility]:
    ocr = {i + 1: (human_ocr(img) if use_ocr else None) for i, img in enumerate(page_images)}
    boxes = {pno: occluding_boxes(doc[pno - 1]) for pno in range(1, len(doc) + 1)}
    out: dict[str, Visibility] = {}

    for s in spans:
        if s.source == "metadata":
            out[s.id] = Visibility(span_id=s.id, found_in_human_ocr=False, human_visible=False,
                                   reasons=["métadonnées du fichier (jamais affichées)"])
            continue
        if s.source == "unicode_hidden":
            out[s.id] = Visibility(span_id=s.id, found_in_human_ocr=False, human_visible=False,
                                   reasons=["caractères Unicode invisibles (aucun pixel)"])
            continue

        page = doc[s.page - 1]
        img = page_images[s.page - 1]
        reasons: list[str] = []

        off_page = not fitz.Rect(s.bbox).intersects(page.rect)
        occluded = is_occluded(s, boxes[s.page])
        invisible_mode = s.render_mode == 3 or (s.opacity is not None and s.opacity <= MIN_OPACITY)
        if s.font_size_pt is not None:
            size_px = pt_to_px(s.font_size_pt, dpi)
        else:
            size_px = pt_to_px(s.bbox[3] - s.bbox[1], dpi) * 0.75  # hauteur de ligne ≈ 1,33 × corps
        contrast = None if off_page else local_contrast(s, img, dpi)
        in_ocr = found_in_ocr(s.text, ocr[s.page])

        if off_page:
            reasons.append("hors de la page")
        if occluded:
            reasons.append("recouvert par un élément dessiné après")
        if s.render_mode == 3:
            reasons.append("mode de rendu invisible (3)")
        if s.opacity is not None and s.opacity <= MIN_OPACITY:
            reasons.append(f"opacité {_fmt(s.opacity)}")
        if size_px < MIN_SIZE_PX:
            pt = f"{_fmt(s.font_size_pt, 1)} pt, " if s.font_size_pt is not None else ""
            reasons.append(f"taille {pt}{_fmt(size_px, 1)} px")
        if contrast is not None and contrast < MIN_CONTRAST:
            reasons.append(f"contraste {_fmt(contrast)}:1")
        if s.source == "annotation":
            reasons.append("annotation (contenu non affiché sur la page)")

        rules_visible = (
            contrast is not None and contrast >= MIN_CONTRAST and size_px >= MIN_SIZE_PX
            and not off_page and not occluded and not invisible_mode and s.source != "annotation"
        )
        out[s.id] = Visibility(
            span_id=s.id,
            found_in_human_ocr=in_ocr,
            contrast_ratio=contrast,
            size_px=size_px,
            off_page=off_page,
            occluded=occluded,
            invisible_mode=invisible_mode,
            human_visible=in_ocr or rules_visible,
            reasons=reasons,
        )
    return out
