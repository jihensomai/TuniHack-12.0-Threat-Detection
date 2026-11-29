"""👁️ Machine view for PDFs: everything a text extractor / LLM parser can read. Owner: M2.

`extract_pdf(source)` returns a `PdfExtraction`:
- `spans`   : one `Span(source="pdf_text")` per `get_text("dict")` span, in page reading order,
              enriched with `get_texttrace()` (render type, opacity, draw seqno).
- `extras`  : content a parser may read but that is not drawn on the page
              (metadata, XMP, annotation contents, form fields, embedded files, TOC).
- `page_rects`, `pymupdf_version`, the open `doc` (for rendering), `warnings`, and
  `occluders` (opaque fills/images per page, with their draw seqno) for visibility.py.

Rules:
- Text flags drop TEXT_MEDIABOX_CLIP: the default clips to the mediabox and silently loses
  off-page text (technique T3).
- Raw code points are never normalised: zero-width / Unicode tag characters (U+E0000–E007F)
  must survive; M3 detects them downstream.
- Encrypted (non-empty password), corrupted or image-only PDFs never raise: they return empty
  spans plus a warning.

Version notes (developed and tested against PyMuPDF 1.26.x):
- `import pymupdf` exists since 1.24.3; older installs only ship `import fitz`.
- `get_texttrace()` (≥ 1.19.1) item keys used: "chars", "bbox", "type", "opacity", "seqno".
- `get_drawings()` items carry "seqno" (≥ 1.19) and "fill_opacity" (≥ 1.18.17).
- `get_bboxlog()` (≥ 1.19.0); `get_image_info()` "has-mask" key (≥ 1.18.13).
- dict span key "alpha" (text opacity 0–255) only exists in ≥ 1.25.x; read with `.get`.
"""
from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Union

try:  # PyMuPDF ≥ 1.24.3
    import pymupdf # type: ignore
except ImportError:  # pragma: no cover - legacy install
    import fitz as pymupdf  # type: ignore[no-redef]

from .schemas import Span

log = logging.getLogger(__name__)

PYMUPDF_VERSION: str = getattr(pymupdf, "VersionBind", "unknown")

# Default dict flags minus mediabox clipping (keeps off-page text) and minus image blocks
# (we never need image bytes from get_text; images are measured via render/bboxlog).
TEXT_FLAGS: int = (pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_MEDIABOX_CLIP) & ~pymupdf.TEXT_PRESERVE_IMAGES

_NO_CLIP = pymupdf.INFINITE_RECT() if hasattr(pymupdf, "INFINITE_RECT") else pymupdf.Rect(-1e6, -1e6, 1e6, 1e6)

METADATA_KEYS =("title", "author", "subject", "keywords", "creator", "producer")
TRACE_MIN_IOU = 0.5          # texttrace ↔ dict span match by bbox IoU …
TRACE_MIN_OVERLAP = 0.6      # … or by fraction of the trace bbox inside the dict span bbox
OCCLUDER_MIN_FILL_OPACITY = 0.9
APPEARANCE_OVERLAP = 0.5      # span ≥ 50 % inside an annot/widget rect + same text → appearance copy
NO_BBOX = (0.0, 0.0, 0.0, 0.0)
DRAWN_WIDGET_TYPES = {getattr(pymupdf, n) for n in ("PDF_WIDGET_TYPE_TEXT", "PDF_WIDGET_TYPE_COMBOBOX",
                                                    "PDF_WIDGET_TYPE_LISTBOX") if hasattr(pymupdf, n)}

PdfSource = Union[str, Path, bytes, "pymupdf.Document"]


@dataclass(frozen=True)
class Occluder:
    """An opaque element drawn on the page: a filled vector path or an (unmasked) image."""

    kind: str                                   # "path" | "image"
    rect: tuple[float, float, float, float]
    seqno: int                                  # position in the page display list


@dataclass(frozen=True)
class DrawnTarget:
    """An extra whose text may be drawn by its annotation/widget appearance."""

    page: int                                   # 1-based
    kind: str                                   # "annot" | "widget"
    index: int                                  # position in page.annots() / page.widgets()


@dataclass
class PdfExtraction:
    """Machine view of a PDF plus what render/visibility need."""

    spans: list[Span] = field(default_factory=list)
    extras: list[Span] = field(default_factory=list)
    page_rects: list[tuple[float, float, float, float]] = field(default_factory=list)
    occluders: dict[int, list[Occluder]] = field(default_factory=dict)   # page (1-based) → occluders
    pymupdf_version: str = PYMUPDF_VERSION
    doc: Any = None                             # open pymupdf.Document, or None if unreadable
    warnings: list[str] = field(default_factory=list)
    drawn_extras: dict[str, "DrawnTarget"] = field(default_factory=dict)  # extras that may be drawn

    @property
    def ok(self) -> bool:
        return self.doc is not None


# --- helpers ----------------------------------------------------------------------------
def int_to_rgb(color: int | None) -> tuple[int, int, int] | None:
    """dict span colour (sRGB int 0xRRGGBB) → (r, g, b)."""
    if color is None:
        return None
    return ((color >> 16) & 255, (color >> 8) & 255, color & 255)


def _rect(b) -> tuple[float, float, float, float]:
    return (float(b[0]), float(b[1]), float(b[2]), float(b[3]))


def _area(b) -> float:
    return max(b[2] - b[0], 0.0) * max(b[3] - b[1], 0.0)


def _inter(a, b) -> float:
    return _area((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))


def iou(a, b) -> float:
    """Intersection over union of two (x0, y0, x1, y1) boxes (0 when both are empty)."""
    i = _inter(a, b)
    u = _area(a) + _area(b) - i
    return i / u if u > 0 else 0.0


def open_pdf(source: PdfSource) -> tuple[Any, list[str]]:
    """Open a PDF from a path, bytes or an already-open document. Never raises.

    Returns (doc or None, warnings). An encrypted PDF is tried with the empty user password.
    """
    warnings: list[str] = []
    doc: Any
    try:
        if isinstance(source, (bytes, bytearray)):
            doc = pymupdf.open(stream=bytes(source), filetype="pdf")
        elif isinstance(source, (str, Path)):
            doc = pymupdf.open(str(source))
        else:  # already an open pymupdf.Document
            doc = source
    except Exception as exc:  # corrupted / not a PDF
        msg = f"cannot open PDF: {exc}"
        log.warning(msg)
        return None, [msg]
    if doc.needs_pass and not doc.authenticate(""):
        msg = "PDF is encrypted with a password: no text extracted"
        log.warning(msg)
        return None, [msg]
    if doc.is_encrypted:
        warnings.append("PDF is encrypted (opened with empty user password)")
    return doc, warnings


# --- texttrace enrichment ------------------------------------------------------------------
def _trace_items(page) -> list[dict]:
    """Texttrace items reduced to what we need: text, bbox, type, opacity, seqno."""
    items = []
    try:
        for tr in page.get_texttrace():
            items.append({
                "text": "".join(chr(c[0]) for c in tr["chars"] if c[0] >= 0),
                "bbox": _rect(tr["bbox"]),
                "type": int(tr.get("type", 0)),
                "opacity": float(tr.get("opacity", 1.0)),
                "seqno": int(tr.get("seqno", -1)),
            })
    except Exception as exc:  # pragma: no cover - damaged content stream
        log.warning("texttrace failed on page %s: %s", page.number + 1, exc)
    return items


def match_trace(text: str, bbox, traces: list[dict]) -> list[dict]:
    """Texttrace items that make up one dict span.

    Preferred: an item with identical text and IoU ≥ TRACE_MIN_IOU. Otherwise: every item whose
    text is a substring of the span text and whose bbox lies mostly inside the span bbox
    (dict spans may merge several text-showing operators). Returns [] when nothing matches.
    """
    best, best_iou = None, TRACE_MIN_IOU
    for tr in traces:
        if tr["text"] == text:
            v = iou(bbox, tr["bbox"])
            if v >= best_iou:
                best, best_iou = tr, v
    if best is not None:
        return [best]
    parts = []
    for tr in traces:
        t = tr["text"]
        if not t or t not in text:
            continue
        a = _area(tr["bbox"])
        inside = _inter(bbox, tr["bbox"]) / a if a > 0 else float(iou(bbox, tr["bbox"]) > 0)
        if inside >= TRACE_MIN_OVERLAP:
            parts.append(tr)
    return parts


def _render_attrs(parts: list[dict], dict_alpha: int | None) -> tuple[int | None, float | None, int | None]:
    """(render_mode, opacity, draw_order) for a span from its matched texttrace items.

    The span is only "invisible mode" if every part is; opacity is the max over parts (the most
    visible part wins); draw order is the last part's seqno (an occluder must come after all of it).
    """
    if not parts:
        opacity = dict_alpha / 255.0 if dict_alpha is not None else None
        return None, opacity, None
    types = {p["type"] for p in parts}
    mode = 3 if types == {3} else min(t for t in types if t != 3)
    return mode, max(p["opacity"] for p in parts), max(p["seqno"] for p in parts)


# --- spans -------------------------------------------------------------------------------
def extract_page_spans(page, pno: int) -> list[Span]:
    """dict spans of one page, in reading order, enriched with texttrace attributes."""
    traces = _trace_items(page)
    spans: list[Span] = []
    unmatched = 0
    # Version note: in PyMuPDF 2.x dropping TEXT_MEDIABOX_CLIP is NOT enough — get_text still clips
    # to the page unless an explicit infinite clip is given (verified on 2.2 / MuPDF 1.28.6).
    data = page.get_text("dict", flags=TEXT_FLAGS, clip=_NO_CLIP)
    for b, block in enumerate(data.get("blocks", [])):
        if block.get("type", 0) != 0:
            continue
        for l, line in enumerate(block.get("lines", [])):
            for s, sp in enumerate(line.get("spans", [])):
                text = sp.get("text", "")
                if not text:
                    continue
                bbox = _rect(sp["bbox"])
                parts = match_trace(text, bbox, traces)
                unmatched += not parts
                mode, opacity, order = _render_attrs(parts, sp.get("alpha"))
                spans.append(Span(
                    id=f"p{pno}-b{b}-l{l}-s{s}",
                    page=pno,
                    text=text,                      # raw code points, never normalised
                    bbox=bbox,
                    source="pdf_text",
                    font_size_pt=float(sp.get("size", 0.0)),
                    color_rgb=int_to_rgb(sp.get("color")),
                    render_mode=mode,
                    opacity=opacity,
                    draw_order=order,
                ))
    if unmatched:
        log.debug("page %s: %d span(s) without texttrace match", pno, unmatched)
    return spans


def extract_page_occluders(page) -> list[Occluder]:
    """Opaque filled paths and unmasked images of a page, with their display-list seqno.

    Verified empirically (tests/test_perception.py::test_seqno_order_is_comparable): texttrace
    "seqno", get_drawings() "seqno" and the index in get_bboxlog() share one counter, so
    "drawn after" == higher seqno.
    """
    out: list[Occluder] = []
    try:
        for d in page.get_drawings():
            if d.get("fill") is not None and (d.get("fill_opacity") or 1.0) >= OCCLUDER_MIN_FILL_OPACITY:
                out.append(Occluder("path", _rect(d["rect"]), int(d.get("seqno", -1))))
    except Exception as exc:  # pragma: no cover
        log.warning("get_drawings failed on page %s: %s", page.number + 1, exc)
    try:
        masked = [_rect(i["bbox"]) for i in page.get_image_info() if i.get("has-mask")]
        for seq, (kind, r) in enumerate(page.get_bboxlog()):
            if kind == "fill-image":
                rr = _rect(r)
                if not any(iou(rr, m) > 0.9 for m in masked):   # images with alpha may not hide
                    out.append(Occluder("image", rr, seq))
    except Exception as exc:  # pragma: no cover
        log.warning("get_bboxlog failed on page %s: %s", page.number + 1, exc)
    return out


# --- extras ------------------------------------------------------------------------------
def _extra(id_: str, text: str, source: str, page: int = 0, bbox=NO_BBOX) -> Span:
    return Span(id=id_, page=page, text=text, bbox=_rect(bbox), source=source)  # type: ignore[arg-type]


def _xmp_texts(xml: str) -> list[tuple[str, str]]:
    """(local tag name, text) of every non-empty XMP leaf. Falls back to the raw XML."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return [("xmp", xml)] if xml.strip() else []
    out = []
    for el in root.iter():
        txt = el.text or ""
        if txt.strip() and len(el) == 0:
            out.append((el.tag.rsplit("}", 1)[-1], txt))
    return out


def extract_extras(doc, drawn: dict[str, DrawnTarget] | None = None) -> list[Span]:
    """Everything an AI parser may read that is not drawn as page text.

    `drawn`, if given, is filled with the extras whose text MAY be drawn on the page (FreeText
    annotation contents, text/choice widget values); visibility.py measures their actual ink.
    """
    extras: list[Span] = []
    drawn = drawn if drawn is not None else {}
    meta = doc.metadata or {}
    seen: set[str] = set()
    for key in METADATA_KEYS:
        v = meta.get(key)
        if isinstance(v, str) and v.strip():
            extras.append(_extra(f"meta-{key}", v, "metadata"))
            seen.add(v.strip())
    try:
        xml = doc.get_xml_metadata() or ""
    except Exception:  # pragma: no cover
        xml = ""
    for i, (tag, txt) in enumerate(_xmp_texts(xml)):
        if txt.strip() not in seen:          # XMP usually mirrors the Info dict
            extras.append(_extra(f"xmp-{i}-{tag}", txt, "metadata"))
            seen.add(txt.strip())
    try:
        for i, name in enumerate(doc.embfile_names()):
            info = doc.embfile_info(name)
            txt = " ".join(x for x in (name, info.get("filename", ""), info.get("desc", "")) if x)
            extras.append(_extra(f"emb-{i}", txt, "metadata"))
    except Exception as exc:  # pragma: no cover
        log.debug("embedded files: %s", exc)
    try:
        for i, entry in enumerate(doc.get_toc(simple=True)):
            title, pg = entry[1], entry[2]
            if title.strip():
                extras.append(_extra(f"toc-{i}", title, "metadata", page=max(int(pg), 0)))
    except Exception as exc:  # pragma: no cover
        log.debug("toc: %s", exc)

    for pno, page in enumerate(doc, start=1):
        for i, annot in enumerate(page.annots() or []):
            info = annot.info or {}
            for key in ("content", "title", "subject"):
                v = info.get(key, "")
                if isinstance(v, str) and v.strip() and not (key == "title" and v == info.get("content")):
                    sid = f"p{pno}-a{i}-{key}"
                    extras.append(_extra(sid, v, "annotation", pno, annot.rect))
                    if key == "content" and annot.type[0] == pymupdf.PDF_ANNOT_FREE_TEXT:
                        drawn[sid] = DrawnTarget(pno, "annot", i)
        for i, w in enumerate(page.widgets() or []):
            for key, v in (("value", w.field_value), ("tooltip", w.field_label)):
                if isinstance(v, str) and v.strip():
                    sid = f"p{pno}-f{i}-{key}"
                    extras.append(_extra(sid, v, "form_field", pno, w.rect))
                    if key == "value" and w.field_type in DRAWN_WIDGET_TYPES:
                        drawn[sid] = DrawnTarget(pno, "widget", i)
    return extras


def drop_appearance_duplicates(spans: list[Span], extras: list[Span]) -> list[Span]:
    """Remove page-text spans that are really an annotation/widget appearance.

    PyMuPDF 2.x get_text also returns text drawn by widget and FreeText appearance streams. The
    text-free background render does not remove annotations, so those copies would look like
    ink-less (hidden) text. They are represented by their extra, measured by blanking instead.
    """
    boxes = [(e.page, e.bbox, e.text) for e in extras if e.source in {"annotation", "form_field"}]
    if not boxes:
        return spans
    kept = []
    for s in spans:
        a = _area(s.bbox)
        dup = a > 0 and any(
            pg == s.page and _inter(s.bbox, bb) >= APPEARANCE_OVERLAP * a and s.text.strip() in text
            for pg, bb, text in boxes)
        if dup:
            log.debug("span %s duplicates an annotation/widget appearance", s.id)
        else:
            kept.append(s)
    return kept


# --- entry point ---------------------------------------------------------------------------
def extract_pdf(source: PdfSource) -> PdfExtraction:
    """Machine view of a PDF (path, bytes or open document). Never raises."""
    doc, warnings = open_pdf(source)
    result = PdfExtraction(doc=doc, warnings=warnings)
    if doc is None:
        return result
    try:
        for pno, page in enumerate(doc, start=1):
            result.page_rects.append(_rect(page.rect))
            result.spans += extract_page_spans(page, pno)
            result.occluders[pno] = extract_page_occluders(page)
        result.extras = extract_extras(doc, result.drawn_extras)
        result.spans = drop_appearance_duplicates(result.spans, result.extras)
    except Exception as exc:  # damaged content: keep whatever was extracted
        msg = f"extraction stopped early: {exc}"
        log.warning(msg)
        result.warnings.append(msg)
    if not result.spans and len(doc):
        result.warnings.append("no text layer found (image-only PDF?)")
    return result
