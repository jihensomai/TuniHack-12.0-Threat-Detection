"""👀 Human view: can a person reading the rendered PDF actually see this span? Owner: M2.

Trick-agnostic: no "if colour == white" rule. The key measurement is the span's INK CONTRIBUTION:
inside its bbox, compare the full render with the text-free background render (render.py).
A span that changes no pixels contributes nothing a human can see — this single test covers
white-on-white, under-image/shape, opacity 0, render mode 3, off-page and very low contrast
(#FAFAFA on white). Hard flags (size, invisible mode, off-page, occlusion geometry) add
explanations and catch cases the pixel test alone could miss.

    human_visible = NOT (invisible_mode or off_page or occluded or size_px < MIN_SIZE_PX
                         or ink_ratio < MIN_INK_RATIO or ink_contrast < MIN_INK_CONTRAST)

All thresholds below are named constants, to be calibrated (evaluation/calibrate_visibility.py).
"""
from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Iterable, Optional

import numpy as np

from .render import bbox_to_px
from .schemas import Span, Visibility

log = logging.getLogger(__name__)

# --- thresholds (calibrate here) ---------------------------------------------------------------
SCREEN_DPI = 96.0               # size_px is measured at screen resolution, not render resolution
MIN_SIZE_PX = 6.0               # below this a glyph is not readable on screen
MIN_OPACITY = 0.1               # text opacity below this is treated as invisible mode
MIN_ON_PAGE_FRACTION = 0.5      # off_page if less than this fraction of the bbox is on the page
OCCLUSION_COVERAGE = 0.8        # an opaque element drawn later covering ≥ 80 % of the bbox hides it
INK_DIFF_LEVEL = 25             # grey-level difference (0–255) for a pixel to count as "ink"
MIN_INK_RATIO = 0.02            # fraction of bbox pixels the span must change to be seen
MIN_INK_CONTRAST = 1.5          # WCAG contrast ink vs local background below which text is unseen
LARGE_TEXT_PX = 48.0            # from this screen size, faint text is still perceived (big glyphs) …
LARGE_INK_DIFF_LEVEL = 8        # … so a smaller grey difference counts as ink …
LARGE_MIN_INK_CONTRAST = 1.05   # … and a lower contrast suffices (calibrated on hard negatives only)
INK_PAD_PX = 1                  # padding around the bbox when measuring ink (anti-aliasing)
RING_PX = 4                     # fallback: width of the ring used to estimate the local background
MIN_EXTRA_INK_PX = 20           # drawn extras (FreeText, form values): min changed pixels at render dpi
IMAGE_MIN_CONTRAST = 3.0        # image_ocr spans (M3): two-colour contrast inside the bbox
OCR_MATCH_SCORE = 90            # rapidfuzz partial_ratio for found_in_human_ocr
OCR_MIN_CHARS = 8               # shorter texts are not OCR-matched (too ambiguous)

GRAY_WEIGHTS = np.array([0.299, 0.587, 0.114], dtype=np.float32)
NOT_RENDERED = {"metadata", "annotation", "form_field"}


@dataclass
class SpanMetrics:
    """All numeric measurements for one span (superset of schemas.Visibility)."""

    span_id: str
    source: str
    size_px: Optional[float] = None
    on_page_fraction: float = 1.0
    ink_ratio: float = 0.0
    ink_contrast: float = 1.0
    invisible_mode: bool = False
    off_page: bool = False
    occluded: bool = False
    occluder_kind: Optional[str] = None
    found_in_human_ocr: bool = False
    bg_method: str = "redaction"
    reasons: list[str] = field(default_factory=list)
    human_visible: bool = False
    drawn_extra: bool = False       # FreeText / form value whose ink was measured

    def to_visibility(self) -> Visibility:
        rendered = self.drawn_extra or (self.source not in NOT_RENDERED and self.source != "unicode_hidden")
        return Visibility(
            span_id=self.span_id,
            found_in_human_ocr=self.found_in_human_ocr,
            contrast_ratio=round(self.ink_contrast, 3) if rendered else None,
            size_px=round(self.size_px, 2) if self.size_px is not None else None,
            off_page=self.off_page,
            occluded=self.occluded,
            invisible_mode=self.invisible_mode,
            human_visible=self.human_visible,
            reasons=list(self.reasons),
        )


# --- colour maths ----------------------------------------------------------------------------
def relative_luminance(rgb) -> float:
    """WCAG 2.x relative luminance of an sRGB colour (0–255 channels)."""
    c = np.asarray(rgb, dtype=float) / 255.0
    c = np.where(c <= 0.03928, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return float(0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2])


def contrast_ratio(rgb1, rgb2) -> float:
    """WCAG contrast ratio, 1.0 (identical) to 21.0 (black on white)."""
    l1, l2 = sorted((relative_luminance(rgb1), relative_luminance(rgb2)), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


def to_gray(img: np.ndarray) -> np.ndarray:
    return img.astype(np.float32) @ GRAY_WEIGHTS


def two_means(pixels: np.ndarray, iters: int = 8) -> tuple[np.ndarray, np.ndarray, float]:
    """k-means k=2 on RGB pixels → (majority centre, minority centre, majority share)."""
    px = pixels.reshape(-1, 3).astype(np.float32)
    if len(px) > 4000:
        px = px[np.random.default_rng(0).choice(len(px), 4000, replace=False)]
    lum = px @ GRAY_WEIGHTS
    centers = np.stack([px[lum.argmax()], px[lum.argmin()]])
    labels = np.zeros(len(px), dtype=int)
    for _ in range(iters):
        labels = ((px[:, None, :] - centers[None]) ** 2).sum(-1).argmin(1)
        for k in (0, 1):
            if (labels == k).any():
                centers[k] = px[labels == k].mean(0)
    share0 = float((labels == 0).mean())
    major, minor = (0, 1) if share0 >= 0.5 else (1, 0)
    return centers[major], centers[minor], max(share0, 1 - share0)


# --- geometry ----------------------------------------------------------------------------------
def _area(b) -> float:
    return max(b[2] - b[0], 0.0) * max(b[3] - b[1], 0.0)


def _inter(a, b) -> float:
    return _area((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))


def on_page_fraction(bbox, page_rect) -> float:
    """Fraction of the bbox inside the page rect (degenerate bbox: 1.0 if its centre is inside)."""
    a = _area(bbox)
    if a <= 0:
        cx, cy = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
        return float(page_rect[0] <= cx <= page_rect[2] and page_rect[1] <= cy <= page_rect[3])
    return _inter(bbox, page_rect) / a


def find_occluder(span: Span, occluders: Iterable) -> Optional[str]:
    """Kind ("path"/"image") of an opaque element drawn AFTER the span covering ≥ OCCLUSION_COVERAGE."""
    if span.draw_order is None or _area(span.bbox) <= 0:
        return None
    a = _area(span.bbox)
    for occ in occluders:
        if occ.seqno > span.draw_order and _inter(span.bbox, occ.rect) >= OCCLUSION_COVERAGE * a:
            return occ.kind
    return None


def _clip(box, shape) -> tuple[int, int, int, int]:
    h, w = shape[:2]
    return max(box[0], 0), max(box[1], 0), min(box[2], w), min(box[3], h)


# --- ink contribution ------------------------------------------------------------------------------
def ink_vs_background(full: np.ndarray, bg: np.ndarray, gfull: np.ndarray, gbg: np.ndarray,
                      box: tuple[int, int, int, int], exclude=(),
                      diff_level: float = INK_DIFF_LEVEL) -> tuple[float, float]:
    """(ink_ratio, ink_contrast) of a pixel box, comparing full render with text-free render.

    `exclude`: pixel boxes of OTHER (smaller) text spans overlapping this box. The text-free render
    removes all text, so without this a large span would be credited with the ink of text drawn over
    it (a watermark behind CV lines, or a big hidden payload placed behind visible text).
    """
    x0, y0, x1, y1 = _clip(box, full.shape)
    if x1 <= x0 or y1 <= y0:
        return 0.0, 1.0
    own = np.ones((y1 - y0, x1 - x0), dtype=bool)
    for ex0, ey0, ex1, ey1 in exclude:
        own[max(ey0 - y0, 0):max(ey1 - y0, 0), max(ex0 - x0, 0):max(ex1 - x0, 0)] = False
    if not own.any():
        return 0.0, 1.0
    mask = (np.abs(gfull[y0:y1, x0:x1] - gbg[y0:y1, x0:x1]) > diff_level) & own
    ratio = float(mask.sum() / own.sum())
    if not mask.any():
        return ratio, 1.0
    ink = np.median(full[y0:y1, x0:x1][mask], axis=0)
    back = np.median(bg[y0:y1, x0:x1][own], axis=0)
    return ratio, contrast_ratio(ink, back)


def ink_local_estimate(full: np.ndarray, gfull: np.ndarray, box: tuple[int, int, int, int]) -> tuple[float, float]:
    """Fallback without background render: ring median = background, k-means k=2 inside the bbox."""
    x0, y0, x1, y1 = _clip(box, full.shape)
    if x1 <= x0 or y1 <= y0:
        return 0.0, 1.0
    rx0, ry0, rx1, ry1 = _clip((x0 - RING_PX, y0 - RING_PX, x1 + RING_PX, y1 + RING_PX), full.shape)
    ring = np.ones((ry1 - ry0, rx1 - rx0), dtype=bool)
    ring[y0 - ry0:y1 - ry0, x0 - rx0:x1 - rx0] = False
    region = full[ry0:ry1, rx0:rx1]
    back = np.median(region[ring], axis=0) if ring.any() else np.median(region.reshape(-1, 3), axis=0)
    inside = full[y0:y1, x0:x1]
    mask = np.abs(gfull[y0:y1, x0:x1] - float(back @ GRAY_WEIGHTS)) > INK_DIFF_LEVEL
    ratio = float(mask.mean())
    if not mask.any():
        return ratio, 1.0
    c_a, c_b, _ = two_means(inside)
    ink = max((c_a, c_b), key=lambda c: abs(float(c @ GRAY_WEIGHTS) - float(back @ GRAY_WEIGHTS)))
    return ratio, contrast_ratio(ink, back)


# --- OCR (optional) -------------------------------------------------------------------------------
def normalize_for_match(text: str) -> str:
    """Comparison key only (never used on extracted text itself)."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text).lower()).strip()


def human_ocr_pages(renders: list[np.ndarray], lang: str = "eng+fra") -> dict[int, str] | None:
    """Plain (unenhanced) OCR of each full render; None if pytesseract/Tesseract is unavailable."""
    try:
        import pytesseract

        pytesseract.get_tesseract_version()
    except Exception:
        return None
    out: dict[int, str] = {}
    for pno, img in enumerate(renders, start=1):
        try:
            out[pno] = normalize_for_match(pytesseract.image_to_string(img, lang=lang))
        except Exception as exc:  # missing language pack etc.
            log.warning("OCR failed on page %s: %s", pno, exc)
            out[pno] = ""
    return out


def found_in_ocr(text: str, ocr_text: str | None) -> bool:
    if not ocr_text:
        return False
    t = normalize_for_match(text)
    if len(t) < OCR_MIN_CHARS:
        return False
    from rapidfuzz import fuzz

    return fuzz.partial_ratio(t, ocr_text) >= OCR_MATCH_SCORE


# --- per-source measurement ------------------------------------------------------------------------------
def _measure_pdf_text(span: Span, m: SpanMetrics, page_rect, full, bg, gfull, gbg, dpi, occluders,
                      exclude=()) -> None:
    pt = span.font_size_pt if span.font_size_pt else (span.bbox[3] - span.bbox[1]) * 0.75
    m.size_px = pt * SCREEN_DPI / 72.0
    m.invisible_mode = span.render_mode == 3 or (span.opacity is not None and span.opacity < MIN_OPACITY)
    m.on_page_fraction = on_page_fraction(span.bbox, page_rect)
    m.off_page = m.on_page_fraction < MIN_ON_PAGE_FRACTION
    m.occluder_kind = find_occluder(span, occluders)
    m.occluded = m.occluder_kind is not None

    box = bbox_to_px(span.bbox, page_rect, dpi, pad=INK_PAD_PX)
    if full is None:
        m.ink_ratio, m.ink_contrast = 0.0, 1.0
    elif bg is not None:
        level = LARGE_INK_DIFF_LEVEL if m.size_px >= LARGE_TEXT_PX else INK_DIFF_LEVEL
        m.ink_ratio, m.ink_contrast = ink_vs_background(full, bg, gfull, gbg, box, exclude, level)
    else:
        m.bg_method = "local-estimate"
        m.ink_ratio, m.ink_contrast = ink_local_estimate(full, gfull, box)

    r = m.reasons
    if span.render_mode == 3:
        r.append("render mode 3 (invisible)")
    if span.opacity is not None and span.opacity < MIN_OPACITY:
        r.append(f"opacity {span.opacity:.2f}")
    if m.off_page:
        r.append(f"off the page ({m.on_page_fraction:.0%} of its box inside the page)")
    if m.occluded:
        r.append(f"covered by {'an image' if m.occluder_kind == 'image' else 'a shape'} drawn after it")
    if m.size_px < MIN_SIZE_PX:
        r.append(f"font {pt:.1f}pt ({m.size_px:.1f}px on screen)")
    if m.ink_ratio < MIN_INK_RATIO:
        r.append(f"draws no visible ink ({m.ink_ratio:.1%} of its pixels change)")
    min_contrast = LARGE_MIN_INK_CONTRAST if m.size_px >= LARGE_TEXT_PX else MIN_INK_CONTRAST
    if m.ink_contrast < min_contrast:
        r.append(f"ink contrast {m.ink_contrast:.2f}:1 vs local background")
    m.human_visible = not r


def smaller_overlapping_boxes(spans: list[Span], page_rects, dpi) -> dict[str, list[tuple[int, int, int, int]]]:
    """For each pdf_text span: pixel boxes of strictly smaller pdf_text spans of its page that overlap it."""
    by_page: dict[int, list[tuple[str, tuple, float]]] = {}
    for s in spans:
        if s.source == "pdf_text" and 0 < s.page <= len(page_rects):
            by_page.setdefault(s.page, []).append((s.id, s.bbox, _area(s.bbox)))
    out: dict[str, list[tuple[int, int, int, int]]] = {}
    for pno, items in by_page.items():
        for sid, bb, a in items:
            out[sid] = [bbox_to_px(ob, page_rects[pno - 1], dpi) for oid, ob, oa in items
                        if oid != sid and oa < a and _inter(bb, ob) > 0]
    return out


def _measure_drawn_extra(span: Span, m: SpanMetrics, page_rect, full, blank, dpi) -> None:
    """FreeText content / form-field value: ink it draws = full render − render with it blanked."""
    m.drawn_extra = True
    m.size_px = None
    x0, y0, x1, y1 = _clip(bbox_to_px(span.bbox, page_rect, dpi), full.shape)
    n_px = 0
    if x1 > x0 and y1 > y0:
        gfull, gblank = to_gray(full[y0:y1, x0:x1]), to_gray(blank[y0:y1, x0:x1])
        mask = np.abs(gfull - gblank) > INK_DIFF_LEVEL
        n_px = int(mask.sum())
        m.ink_ratio = float(mask.mean())
        if n_px:
            ink = np.median(full[y0:y1, x0:x1][mask], axis=0)
            back = np.median(blank[y0:y1, x0:x1].reshape(-1, 3), axis=0)
            m.ink_contrast = contrast_ratio(ink, back)
    if n_px < MIN_EXTRA_INK_PX:
        m.reasons.append(f"{span.source.replace('_', ' ')} value is not drawn on the page")
    elif m.ink_contrast < MIN_INK_CONTRAST:
        m.reasons.append(f"ink contrast {m.ink_contrast:.2f}:1 vs local background")
    m.human_visible = not m.reasons


def _measure_image_text(span: Span, m: SpanMetrics, page_rect, full, dpi) -> None:
    """image_ocr spans (M3): two-colour contrast inside the bbox of the full render."""
    m.size_px = (span.bbox[3] - span.bbox[1]) * 0.75 * SCREEN_DPI / 72.0
    x0, y0, x1, y1 = _clip(bbox_to_px(span.bbox, page_rect, dpi), full.shape) if full is not None else (0, 0, 0, 0)
    if x1 > x0 and y1 > y0:
        a, b, _ = two_means(full[y0:y1, x0:x1])
        m.ink_contrast = contrast_ratio(a, b)
        m.ink_ratio = 1.0
    if m.ink_contrast < IMAGE_MIN_CONTRAST:
        m.reasons.append(f"text in image, contrast {m.ink_contrast:.2f}:1")
    if m.size_px < MIN_SIZE_PX:
        m.reasons.append(f"text in image, {m.size_px:.1f}px on screen")
    m.human_visible = not m.reasons


def measure_spans(
    spans: list[Span],
    renders: list[np.ndarray],
    bg_renders: list[np.ndarray | None],
    page_rects: list[tuple[float, float, float, float]],
    dpi: float,
    *,
    occluders: dict[int, list] | None = None,
    ocr_texts: dict[int, str] | None = None,
    drawn_extras: dict | None = None,
    blank_renders: dict[int, np.ndarray] | None = None,
) -> list[SpanMetrics]:
    """Full measurements for every span (pdf_text, image_ocr, extras, unicode_hidden).

    drawn_extras / blank_renders (extract_pdf.drawn_extras, render.render_blanked_extras): extras
    whose text may be drawn by an appearance stream are measured instead of assumed hidden.
    """
    occluders = occluders or {}
    excludes = smaller_overlapping_boxes(spans, page_rects, dpi)
    drawn_extras = drawn_extras or {}
    blank_renders = blank_renders or {}
    grays: dict[int, tuple] = {}
    out: list[SpanMetrics] = []
    for s in spans:
        m = SpanMetrics(span_id=s.id, source=s.source)
        out.append(m)
        if s.source in NOT_RENDERED:
            idx = s.page - 1
            if (s.id in drawn_extras and s.page in blank_renders and 0 <= idx < len(renders)
                    and idx < len(page_rects)):
                _measure_drawn_extra(s, m, page_rects[idx], renders[idx], blank_renders[s.page], dpi)
            else:
                m.reasons.append("not rendered on the page")
            continue
        if s.source == "unicode_hidden":
            m.reasons.append("invisible Unicode characters (no pixels)")
            continue
        idx = s.page - 1
        if not 0 <= idx < len(page_rects):
            m.reasons.append("not rendered on the page")
            continue
        full = renders[idx] if idx < len(renders) else None
        bg = bg_renders[idx] if idx < len(bg_renders) else None
        if idx not in grays:
            grays[idx] = (to_gray(full) if full is not None else None, to_gray(bg) if bg is not None else None)
        gfull, gbg = grays[idx]
        if s.source == "image_ocr":
            _measure_image_text(s, m, page_rects[idx], full, dpi)
        else:
            _measure_pdf_text(s, m, page_rects[idx], full, bg, gfull, gbg, dpi, occluders.get(s.page, []),
                              excludes.get(s.id, []))
        if ocr_texts is not None:
            m.found_in_human_ocr = found_in_ocr(s.text, ocr_texts.get(s.page))
    return out


def assess_visibility(
    spans: list[Span],
    renders: list[np.ndarray],
    bg_renders: list[np.ndarray | None],
    page_rects: list[tuple[float, float, float, float]],
    dpi: float,
    *,
    occluders: dict[int, list] | None = None,
    ocr_texts: dict[int, str] | None = None,
    drawn_extras: dict | None = None,
    blank_renders: dict[int, np.ndarray] | None = None,
) -> list[Visibility]:
    """One schemas.Visibility per span, same order as `spans`."""
    return [m.to_visibility() for m in measure_spans(
        spans, renders, bg_renders, page_rects, dpi, occluders=occluders, ocr_texts=ocr_texts,
        drawn_extras=drawn_extras, blank_renders=blank_renders)]


# --- backward-compatible entry point used by pipeline.py (M5) ---------------------------------------
def assess(spans: list[Span], doc, page_images: list[np.ndarray], dpi: float = 144,
           use_ocr: bool = True) -> dict[str, Visibility]:
    """Legacy signature: computes background renders / occluders from `doc`, returns {span_id: Visibility}."""
    from .extract_pdf import extract_extras, extract_page_occluders
    from .render import render_background, render_blanked_extras

    page_rects = [tuple(p.rect) for p in doc]
    bg = render_background(doc, dpi)
    occ = {pno: extract_page_occluders(page) for pno, page in enumerate(doc, start=1)}
    ocr = human_ocr_pages(page_images) if use_ocr else None
    drawn: dict = {}
    extract_extras(doc, drawn)
    blank = render_blanked_extras(doc, drawn.values(), dpi)
    vis = assess_visibility(spans, page_images, bg, page_rects, dpi, occluders=occ, ocr_texts=ocr,
                            drawn_extras=drawn, blank_renders=blank)
    return {v.span_id: v for v in vis}
