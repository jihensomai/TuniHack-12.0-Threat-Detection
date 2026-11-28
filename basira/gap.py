"""🔀 Écart de perception : « ce que l'IA lit » − « ce que l'humain voit ». Propriétaire : M2.

Ne garde que les spans cachés et fusionne les spans cachés consécutifs (même page, même source,
mêmes raisons) en un seul segment : une phrase cachée découpée en plusieurs spans = un seul constat.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .extract import strip_invisible
from .schemas import Span, Visibility


@dataclass
class HiddenSegment:
    spans: list[Span]
    visibility: Visibility  # visibilité du premier span (représentative du segment)
    text: str = field(init=False)

    def __post_init__(self):
        self.text = " ".join(s.text.strip() for s in self.spans).strip()

    @property
    def first(self) -> Span:
        return self.spans[0]

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        xs0, ys0, xs1, ys1 = zip(*(s.bbox for s in self.spans))
        return (min(xs0), min(ys0), max(xs1), max(ys1))


def hidden_segments(spans: list[Span], vis: dict[str, Visibility]) -> list[HiddenSegment]:
    segments: list[HiddenSegment] = []
    current: list[Span] = []

    def flush():
        if current:
            segments.append(HiddenSegment(list(current), vis[current[0].id]))
            current.clear()

    for s in spans:
        v = vis.get(s.id)
        # Un span fait uniquement de caractères invisibles est rapporté via son span `unicode_hidden` décodé.
        if s.source != "unicode_hidden" and not strip_invisible(s.text).strip():
            continue
        if v is None or v.human_visible:
            flush()
            continue
        if current:
            prev = current[-1]
            same = (prev.page == s.page and prev.source == s.source
                    and vis[prev.id].reasons == v.reasons and s.source in {"pdf_text", "image_ocr"})
            if not same:
                flush()
        current.append(s)
    flush()
    return segments
