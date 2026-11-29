"""🔀 Perception gap: MACHINE VIEW − HUMAN VIEW = hidden content. Owner: M2.

`find_hidden_segments(spans, extras, visibilities, metrics=None)` keeps the spans a human cannot
see and merges adjacent hidden page-text spans (same page, same or next line, close boxes) into
SEGMENTS, so the intent judge (M4) gets whole sentences instead of fragments. Each segment carries
numeric `features` for the classifier (see HANDOFF_M2.md for names and meanings).
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from typing import Iterable, Optional

from .extract import strip_invisible
from .schemas import Span, Visibility
from .visibility import MIN_INK_CONTRAST, MIN_INK_RATIO, MIN_SIZE_PX, NOT_RENDERED, SpanMetrics

MERGEABLE = {"pdf_text"}
SAME_LINE_TOL = 0.5          # |Δ centre-y| < 0.5 × line height → same line
MAX_WORD_GAP = 3.0           # same line: horizontal gap < 3 × line height
MAX_LINE_GAP = 1.0           # next line: vertical gap < 1 × line height
SPACE_GAP = 0.15             # same line: insert a space if gap > 0.15 × line height

# Most specific explanation first: used to pick a segment's dominant hiding reason.
REASON_PRIORITY = (
    "render mode 3", "opacity", "off the page", "covered by", "font", "ink contrast",
    "draws no visible ink", "text in image", "not rendered", "invisible Unicode",
)
UNKNOWN = -1.0


@dataclass
class HiddenSegment:
    """A run of hidden content handed to the intent judge."""

    text: str
    page: int
    bbox: tuple[float, float, float, float]
    span_ids: list[str]
    source: str
    reason: str
    features: dict[str, float]
    spans: list[Span] = field(repr=False, default_factory=list)
    visibility: Optional[Visibility] = None          # aggregate, human_visible=False

    @property
    def first(self) -> Span:
        """First span (legacy accessor used by pipeline.py)."""
        return self.spans[0]


# --- helpers -------------------------------------------------------------------------------------
def _height(s: Span) -> float:
    return max(s.bbox[3] - s.bbox[1], 0.5)


def adjacency(prev: Span, cur: Span) -> Optional[str]:
    """"same_line", "next_line" or None if the two spans should not be merged."""
    if prev.page != cur.page or prev.source not in MERGEABLE or cur.source not in MERGEABLE:
        return None
    h = max(_height(prev), _height(cur))
    dy = (cur.bbox[1] + cur.bbox[3]) / 2 - (prev.bbox[1] + prev.bbox[3]) / 2
    if abs(dy) < SAME_LINE_TOL * h:
        gap = cur.bbox[0] - prev.bbox[2]
        return "same_line" if -h < gap < MAX_WORD_GAP * h else None
    if dy > 0 and cur.bbox[1] - prev.bbox[3] < MAX_LINE_GAP * h:
        return "next_line"
    return None


def join_text(parts: list[Span], kinds: list[str]) -> str:
    """Concatenate span texts, adding a space where the layout implies one."""
    out = parts[0].text
    for prev, cur, kind in zip(parts, parts[1:], kinds):
        boundary_ws = out[-1:].isspace() or cur.text[:1].isspace()
        gap = cur.bbox[0] - prev.bbox[2]
        need_space = kind == "next_line" or gap > SPACE_GAP * max(_height(prev), _height(cur))
        out += ("" if boundary_ws or not need_space else " ") + cur.text
    return out.strip()


def dominant_reason(spans: list[Span], vis: dict[str, Visibility]) -> str:
    """Highest-priority reason of the longest span (most chars) of the segment."""
    main = max(spans, key=lambda s: len(s.text.strip()))
    reasons = vis[main.id].reasons if main.id in vis else []
    for key in REASON_PRIORITY:
        for r in reasons:
            if r.startswith(key):
                return r
    return reasons[0] if reasons else "not visible to a human reader"


def segment_features(spans: list[Span], vis: dict[str, Visibility],
                     metrics: dict[str, SpanMetrics] | None, text: str) -> dict[str, float]:
    """Numeric features for M4's classifier (names documented in HANDOFF_M2.md)."""
    vs = [vis[s.id] for s in spans if s.id in vis]
    ms = [metrics[s.id] for s in spans if metrics and s.id in metrics]
    sizes = [v.size_px for v in vs if v.size_px is not None]
    contrasts = [v.contrast_ratio for v in vs if v.contrast_ratio is not None]
    inks = [m.ink_ratio for m in ms]
    min_size = min(sizes) if sizes else UNKNOWN
    max_ink = max(inks) if inks else UNKNOWN
    max_contrast = max(contrasts) if contrasts else UNKNOWN
    rendered = spans[0].source not in NOT_RENDERED and spans[0].source != "unicode_hidden"
    return {
        "min_size_px": float(min_size),
        "max_ink_ratio": float(max_ink),
        "max_ink_contrast": float(max_contrast),
        "min_on_page_fraction": float(min((m.on_page_fraction for m in ms), default=UNKNOWN)),
        "flag_invisible_mode": float(any(v.invisible_mode for v in vs)),
        "flag_off_page": float(any(v.off_page for v in vs)),
        "flag_occluded": float(any(v.occluded for v in vs)),
        "flag_occluded_by_image": float(any(m.occluder_kind == "image" for m in ms)),
        "flag_small_font": float(rendered and 0 <= min_size < MIN_SIZE_PX),
        "flag_low_ink": float(rendered and 0 <= max_ink < MIN_INK_RATIO),
        "flag_low_contrast": float(rendered and 0 <= max_contrast < MIN_INK_CONTRAST),
        "flag_not_rendered": float(not rendered),
        "flag_found_in_human_ocr": float(any(v.found_in_human_ocr for v in vs)),
        "char_count": float(len(text)),
        "n_spans": float(len(spans)),
    }


def aggregate_visibility(spans: list[Span], vis: dict[str, Visibility], reason: str) -> Visibility:
    """One Visibility summarising a segment (worst case per field, dominant reason first)."""
    vs = [vis[s.id] for s in spans if s.id in vis]
    sizes = [v.size_px for v in vs if v.size_px is not None]
    contrasts = [v.contrast_ratio for v in vs if v.contrast_ratio is not None]
    reasons = [reason] + [r for v in vs for r in v.reasons if r != reason]
    return Visibility(
        span_id=spans[0].id,
        found_in_human_ocr=any(v.found_in_human_ocr for v in vs),
        contrast_ratio=max(contrasts) if contrasts else None,
        size_px=min(sizes) if sizes else None,
        off_page=any(v.off_page for v in vs),
        occluded=any(v.occluded for v in vs),
        invisible_mode=any(v.invisible_mode for v in vs),
        human_visible=False,
        reasons=list(dict.fromkeys(reasons)),
    )


def _union(spans: Iterable[Span]) -> tuple[float, float, float, float]:
    xs0, ys0, xs1, ys1 = zip(*(s.bbox for s in spans))
    return (min(xs0), min(ys0), max(xs1), max(ys1))


def _make_segment(group: list[Span], kinds: list[str], vis, metrics) -> HiddenSegment:
    text = join_text(group, kinds) if group[0].source in MERGEABLE else group[0].text
    reason = dominant_reason(group, vis)
    return HiddenSegment(
        text=text,
        page=group[0].page,
        bbox=_union(group),
        span_ids=[s.id for s in group],
        source=group[0].source,
        reason=reason,
        features=segment_features(group, vis, metrics, text),
        spans=list(group),
        visibility=aggregate_visibility(group, vis, reason),
    )


def _has_content(s: Span) -> bool:
    """Whitespace, control chars (e.g. NULs MuPDF emits for unmapped glyphs) and invisible code points
    are not content; a span made only of invisible chars is reported through M3's decoded
    `unicode_hidden` span instead."""
    if s.source == "unicode_hidden":
        return bool(s.text.strip())
    return any(not ch.isspace() and unicodedata.category(ch) != "Cc" for ch in strip_invisible(s.text))


# --- entry points ------------------------------------------------------------------------------------
def find_hidden_segments(
    spans: list[Span],
    extras: list[Span],
    visibilities: list[Visibility] | dict[str, Visibility],
    metrics: list[SpanMetrics] | None = None,
) -> list[HiddenSegment]:
    """Hidden segments, in document order (page text first, then extras)."""
    vis = visibilities if isinstance(visibilities, dict) else {v.span_id: v for v in visibilities}
    mets = {m.span_id: m for m in metrics} if metrics else None
    segments: list[HiddenSegment] = []
    group: list[Span] = []
    kinds: list[str] = []

    def flush() -> None:
        if group:
            segments.append(_make_segment(group, kinds, vis, mets))
            group.clear()
            kinds.clear()

    for s in list(spans) + list(extras):
        v = vis.get(s.id)
        if not _has_content(s):
            continue                      # whitespace never breaks or starts a run
        if v is None or v.human_visible:
            flush()
            continue
        kind = adjacency(group[-1], s) if group else None
        if group and kind is None:
            flush()
        if group:
            kinds.append(kind)            # type: ignore[arg-type]
        group.append(s)
        if s.source not in MERGEABLE:
            flush()
    flush()
    return segments


def hidden_segments(spans: list[Span], vis: dict[str, Visibility]) -> list[HiddenSegment]:
    """Legacy signature used by pipeline.py (M5)."""
    return find_hidden_segments(spans, [], vis)
