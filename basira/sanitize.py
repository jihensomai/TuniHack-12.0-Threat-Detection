"""🧼 "Human view" text: only what a person can see is passed to the screening LLM. Owner: M2.

`human_view_text(spans, visibilities)` keeps human-visible page spans in reading order (the
extraction order, grouped by page) and rebuilds line and paragraph breaks from the geometry.
Invisible code points (zero-width, Unicode tags) are dropped from this OUTPUT only.
"""
from __future__ import annotations

from .extract import strip_invisible
from .schemas import Span, Visibility

PAGE_SOURCES = {"pdf_text", "image_ocr", "form_field", "annotation"}  # extras only if measured visible
SAME_LINE_TOL = 0.5      # |Δ centre-y| < 0.5 × line height → same line
PARAGRAPH_GAP = 0.8      # vertical gap > 0.8 × line height → blank line (new paragraph)
SPACE_GAP = 0.15         # same line: insert a space if horizontal gap > 0.15 × line height


def _h(s: Span) -> float:
    return max(s.bbox[3] - s.bbox[1], 1.0)


def separator(prev: Span, cur: Span, text_so_far: str) -> str:
    """'' / ' ' (same line), '\\n' (next line) or '\\n\\n' (new paragraph) between two spans."""
    h = max(_h(prev), _h(cur))
    dy = (cur.bbox[1] + cur.bbox[3]) / 2 - (prev.bbox[1] + prev.bbox[3]) / 2
    if abs(dy) < SAME_LINE_TOL * h:
        if text_so_far[-1:].isspace() or cur.text[:1].isspace():
            return ""
        return " " if cur.bbox[0] - prev.bbox[2] > SPACE_GAP * h else ""
    if cur.bbox[1] - prev.bbox[3] > PARAGRAPH_GAP * h:
        return "\n\n"
    return "\n"


def human_view_text(spans: list[Span], visibilities: list[Visibility] | dict[str, Visibility]) -> str:
    """Visible text only, pages separated by a blank line."""
    vis = visibilities if isinstance(visibilities, dict) else {v.span_id: v for v in visibilities}
    kept = [s for s in spans if s.source in PAGE_SOURCES and s.id in vis and vis[s.id].human_visible]
    kept.sort(key=lambda s: s.page)  # stable: keeps reading order within a page
    pages: dict[int, str] = {}
    prev: Span | None = None
    for s in kept:
        text = strip_invisible(s.text)
        if not text.strip():
            continue
        cur = pages.get(s.page)
        if cur is None or prev is None or prev.page != s.page:
            pages[s.page] = text
        else:
            sep = separator(prev, s, cur)
            pages[s.page] = (cur.rstrip(" ") if "\n" in sep else cur) + sep + (text.lstrip(" ") if "\n" in sep else text)
        prev = s
    return "\n\n".join(t.strip() for _, t in sorted(pages.items()))
