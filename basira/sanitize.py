"""🧼 Texte « vue humaine » : seul ce qu'un humain voit est transmis à l'IA de tri. Propriétaire : M2."""
from __future__ import annotations

from .extract import strip_invisible
from .schemas import Span, Visibility

PAGE_SOURCES = {"pdf_text", "image_ocr", "form_field"}


def human_view_text(spans: list[Span], vis: dict[str, Visibility]) -> str:
    """Texte visible, dans l'ordre de lecture (page, puis ordre du flux de contenu)."""
    kept = [s for s in spans if s.source in PAGE_SOURCES and vis.get(s.id) and vis[s.id].human_visible]
    kept.sort(key=lambda s: (s.page, s.source != "pdf_text", s.draw_order if s.draw_order is not None else 0, s.bbox[1], s.bbox[0]))
    pages: dict[int, list[str]] = {}
    prev: Span | None = None
    for s in kept:
        parts = pages.setdefault(s.page, [])
        if parts and prev is not None:
            line_h = max(prev.bbox[3] - prev.bbox[1], 1.0)
            parts.append("\n" if abs(s.bbox[1] - prev.bbox[1]) > 0.5 * line_h else "")
        parts.append(strip_invisible(s.text))
        prev = s
    return "\n\n".join("".join(parts).strip() for _, parts in sorted(pages.items()))
