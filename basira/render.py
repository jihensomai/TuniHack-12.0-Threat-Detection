"""🖼️ What a PDF viewer shows a human. Owner: M2.

- `render_pages(doc, dpi)`      : full RGB render of every page (annotations included).
- `render_background(doc, dpi)` : the same pages with ALL TEXT REMOVED, images and vector graphics
  kept. Diffing the two tells, pixel by pixel, what the text layer actually contributes to the
  page (see visibility.py: "ink contribution").

Background method (logged): a page-wide redaction applied on an in-memory copy with
`images=PDF_REDACT_IMAGE_NONE, graphics=PDF_REDACT_LINE_ART_NONE` (PyMuPDF ≥ 1.24.2 for
`graphics`, ≥ 1.25 for `text`). If that is unavailable, `render_background` returns None for the
pages and visibility.py falls back to a local estimate (pixel ring + k-means k=2).
"""
from __future__ import annotations

import inspect
import logging

import numpy as np

try:
    import pymupdf
except ImportError:  # pragma: no cover
    import fitz as pymupdf  # type: ignore[no-redef]

log = logging.getLogger(__name__)

DEFAULT_DPI = 144
BG_METHOD_REDACT = "redaction"
BG_METHOD_FALLBACK = "local-estimate"


def pt_to_px(value: float, dpi: float = DEFAULT_DPI) -> float:
    """PDF points (1/72 in) → render pixels at `dpi`."""
    return value * dpi / 72.0


def bbox_to_px(bbox, page_rect, dpi: float, pad: int = 0) -> tuple[int, int, int, int]:
    """Span bbox in points → integer pixel box (x0, y0, x1, y1) in the page render (may be empty)."""
    s = dpi / 72.0
    ox, oy = page_rect[0], page_rect[1]
    x0 = int(np.floor((bbox[0] - ox) * s)) - pad
    y0 = int(np.floor((bbox[1] - oy) * s)) - pad
    x1 = int(np.ceil((bbox[2] - ox) * s)) + pad
    y1 = int(np.ceil((bbox[3] - oy) * s)) + pad
    return x0, y0, x1, y1


def _pix_to_array(pix) -> np.ndarray:
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    return img[:, :, :3].copy()


def render_page(page, dpi: float = DEFAULT_DPI, annots: bool = True) -> np.ndarray:
    """One page → RGB uint8 array (H, W, 3)."""
    return _pix_to_array(page.get_pixmap(dpi=dpi, alpha=False, annots=annots))


def render_pages(doc, dpi: float = DEFAULT_DPI) -> list[np.ndarray]:
    """Full render of every page as a human sees it in a viewer (annotations included)."""
    return [render_page(page, dpi) for page in doc]


def _redaction_kwargs() -> dict | None:
    """apply_redactions kwargs that remove text only, or None if this PyMuPDF can't do it."""
    params = inspect.signature(pymupdf.Page.apply_redactions).parameters
    if "graphics" not in params or not hasattr(pymupdf, "PDF_REDACT_LINE_ART_NONE"):
        return None
    kw = {"images": pymupdf.PDF_REDACT_IMAGE_NONE, "graphics": pymupdf.PDF_REDACT_LINE_ART_NONE}
    if "text" in params and hasattr(pymupdf, "PDF_REDACT_TEXT_REMOVE"):
        kw["text"] = pymupdf.PDF_REDACT_TEXT_REMOVE
    return kw


def render_background(doc, dpi: float = DEFAULT_DPI) -> list[np.ndarray | None]:
    """Render of every page with all text removed (images + vector graphics kept).

    Works on an in-memory copy; the caller's document is never modified. Returns a list of None
    (one per page) when the redaction method is unavailable, so the caller uses its fallback.
    """
    kw = _redaction_kwargs()
    if kw is None:
        log.info("background render: %s (apply_redactions lacks graphics=)", BG_METHOD_FALLBACK)
        return [None] * len(doc)
    try:
        copy = pymupdf.open("pdf", doc.tobytes())
    except Exception as exc:
        log.warning("background render: cannot copy document (%s); using %s", exc, BG_METHOD_FALLBACK)
        return [None] * len(doc)
    out: list[np.ndarray | None] = []
    try:
        for page in copy:
            try:
                # Huge rect so text placed beyond the page edges is removed too.
                r = page.rect
                big = pymupdf.Rect(r.x0 - 1e4, r.y0 - 1e4, r.x1 + 1e4, r.y1 + 1e4)
                page.add_redact_annot(big, fill=False)
                page.apply_redactions(**kw)
                out.append(render_page(page, dpi))
            except Exception as exc:
                log.warning("background render failed on page %s: %s", page.number + 1, exc)
                out.append(None)
    finally:
        copy.close()
    log.debug("background render: %s", BG_METHOD_REDACT)
    return out


def render_blanked_extras(doc, targets, dpi: float = DEFAULT_DPI) -> dict[int, np.ndarray]:
    """Renders of the pages holding `targets` (extract_pdf.DrawnTarget) with those values blanked.

    Diffing this against the full render isolates exactly the pixels a FreeText annotation or a
    form-field value draws: an extra that changes no pixels is not seen. Works on an in-memory
    copy; pages that cannot be processed are left out (the caller then treats the extra as hidden).
    """
    by_page: dict[int, list] = {}
    for t in targets:
        by_page.setdefault(t.page, []).append(t)
    if not by_page:
        return {}
    try:
        copy = pymupdf.open("pdf", doc.tobytes())
    except Exception as exc:
        log.warning("blanked render: cannot copy document (%s)", exc)
        return {}
    out: dict[int, np.ndarray] = {}
    try:
        for pno, ts in by_page.items():
            try:
                page = copy[pno - 1]
                annots = list(page.annots() or [])
                widgets = list(page.widgets() or [])
                for t in ts:
                    if t.kind == "widget" and t.index < len(widgets):
                        w = widgets[t.index]
                        w.field_value = ""
                        w.update()
                    elif t.kind == "annot" and t.index < len(annots):
                        # set_info(content="") does not regenerate a FreeText appearance (2.2):
                        # remove the annotation instead.
                        page.delete_annot(annots[t.index])
                out[pno] = render_page(copy[pno - 1], dpi)
            except Exception as exc:
                log.warning("blanked render failed on page %s: %s", pno, exc)
    finally:
        copy.close()
    return out
