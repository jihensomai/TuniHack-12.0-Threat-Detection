"""PDF perception engine, one call: machine view → render → human view → gap → clean text. Owner: M2.

    from basira.perception import analyze_pdf_perception
    res = analyze_pdf_perception("cv.pdf")          # path, bytes or open pymupdf.Document
    res.hidden_segments, res.clean_text, res.visibilities, res.timings

CLI (debug):
    python -m basira.perception file.pdf [more.pdf ...] --debug-dir out/
"""
from __future__ import annotations

import argparse
import logging
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .extract import extract_unicode_hidden
from .extract_pdf import PYMUPDF_VERSION, PdfSource, extract_pdf
from .gap import HiddenSegment, find_hidden_segments
from .render import DEFAULT_DPI, bbox_to_px, render_background, render_blanked_extras, render_pages
from .sanitize import human_view_text
from .schemas import Span, Visibility
from .visibility import SpanMetrics, human_ocr_pages, measure_spans

log = logging.getLogger(__name__)


@dataclass
class PerceptionResult:
    """Everything the perception engine produced for one PDF."""

    spans: list[Span] = field(default_factory=list)
    extras: list[Span] = field(default_factory=list)
    visibilities: list[Visibility] = field(default_factory=list)      # spans then extras, same order
    metrics: list[SpanMetrics] = field(default_factory=list)           # same order as visibilities
    hidden_segments: list[HiddenSegment] = field(default_factory=list)
    clean_text: str = ""
    renders: list[np.ndarray] = field(default_factory=list)
    bg_renders: list[np.ndarray | None] = field(default_factory=list)
    page_rects: list[tuple[float, float, float, float]] = field(default_factory=list)
    dpi: float = DEFAULT_DPI
    timings: dict[str, float] = field(default_factory=dict)            # seconds per stage
    warnings: list[str] = field(default_factory=list)
    pymupdf_version: str = PYMUPDF_VERSION

    @property
    def visibility_by_id(self) -> dict[str, Visibility]:
        return {v.span_id: v for v in self.visibilities}


def analyze_pdf_perception(source: PdfSource, dpi: float = DEFAULT_DPI, use_ocr: bool | None = None,
                           extra_spans: list[Span] | None = None) -> PerceptionResult:
    """Run extract → render → visibility → gap → sanitize. Never raises on bad PDFs.

    use_ocr: None = plain OCR if Tesseract is installed, False = never, True = try.
    extra_spans: optional spans from other extractors (e.g. M3 image_ocr) to assess as well.
    """
    t: dict[str, float] = {}
    t0 = time.perf_counter()
    ext = extract_pdf(source)
    t["extract"] = time.perf_counter() - t0
    # M3's decoder: tag characters / zero-width runs become `unicode_hidden` extras (T8).
    extras = ext.extras + extract_unicode_hidden(ext.spans + ext.extras)
    res = PerceptionResult(spans=ext.spans, extras=extras, page_rects=ext.page_rects, dpi=dpi,
                           warnings=list(ext.warnings), timings=t)
    if not ext.ok:
        return res
    owns_doc = not hasattr(source, "load_page")
    try:
        t1 = time.perf_counter()
        res.renders = render_pages(ext.doc, dpi)
        t["render"] = time.perf_counter() - t1
        t1 = time.perf_counter()
        res.bg_renders = render_background(ext.doc, dpi)
        t["render_background"] = time.perf_counter() - t1
        blank = render_blanked_extras(ext.doc, ext.drawn_extras.values(), dpi)
        if any(b is None for b in res.bg_renders):
            res.warnings.append("background render unavailable on some pages: local estimate used")

        t1 = time.perf_counter()
        ocr = human_ocr_pages(res.renders) if use_ocr is not False else None
        if use_ocr and ocr is None:
            res.warnings.append("Tesseract not available: found_in_human_ocr is always False")
        t["ocr"] = time.perf_counter() - t1

        t1 = time.perf_counter()
        page_spans = res.spans + list(extra_spans or [])
        res.metrics = measure_spans(page_spans + res.extras, res.renders, res.bg_renders, res.page_rects,
                                    dpi, occluders=ext.occluders, ocr_texts=ocr,
                                    drawn_extras=ext.drawn_extras, blank_renders=blank)
        res.visibilities = [m.to_visibility() for m in res.metrics]
        t["visibility"] = time.perf_counter() - t1

        t1 = time.perf_counter()
        res.hidden_segments = find_hidden_segments(page_spans, res.extras, res.visibilities, res.metrics)
        res.clean_text = human_view_text(page_spans + res.extras, res.visibilities)
        t["gap_sanitize"] = time.perf_counter() - t1
    except Exception as exc:  # never crash the caller on a weird PDF
        log.exception("perception failed")
        res.warnings.append(f"perception failed: {exc}")
    finally:
        if owns_doc:
            ext.doc.close()
    t["total"] = time.perf_counter() - t0
    return res


# --- CLI -------------------------------------------------------------------------------------
def _flags(m: SpanMetrics) -> str:
    return "".join(c for c, on in (("I", m.invisible_mode), ("O", m.off_page), ("C", m.occluded)) if on) or "-"


def save_debug_overlays(res: PerceptionResult, out_dir: Path, stem: str) -> list[Path]:
    """Full renders with red boxes on hidden page spans (simple debug overlay)."""
    from PIL import Image, ImageDraw

    out_dir.mkdir(parents=True, exist_ok=True)
    hidden = {m.span_id for m in res.metrics if not m.human_visible}
    paths = []
    for pno, img in enumerate(res.renders, start=1):
        im = Image.fromarray(img)
        draw = ImageDraw.Draw(im)
        for s in res.spans:
            if s.page == pno and s.id in hidden and s.text.strip():
                x0, y0, x1, y1 = bbox_to_px(s.bbox, res.page_rects[pno - 1], res.dpi, pad=2)
                draw.rectangle([x0, y0, x1, y1], outline=(255, 0, 0), width=2)
        p = out_dir / f"{stem}_p{pno}.png"
        im.save(p)
        paths.append(p)
    return paths


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m basira.perception", description="Basira PDF perception debug")
    ap.add_argument("pdfs", nargs="+", type=Path)
    ap.add_argument("--debug-dir", type=Path, default=None, help="save PNGs with hidden spans boxed in red")
    ap.add_argument("--dpi", type=float, default=DEFAULT_DPI)
    ap.add_argument("--ocr", action="store_true", help="run plain OCR (needs Tesseract)")
    ap.add_argument("--all", action="store_true", help="list visible spans too")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    for pdf in args.pdfs:
        res = analyze_pdf_perception(pdf, dpi=args.dpi, use_ocr=True if args.ocr else False)
        print(f"\n=== {pdf}  (PyMuPDF {res.pymupdf_version}, {len(res.renders)} page(s), "
              f"{res.timings.get('total', 0):.2f}s)")
        for w in res.warnings:
            print(f"  ! {w}")
        by_id = {s.id: s for s in res.spans + res.extras}
        print(f"  {'text':<42} {'src':<10} {'size_px':>7} {'ink%':>6} {'contr':>6} {'flags':>5}  vis")
        for m in res.metrics:
            s = by_id.get(m.span_id)
            if s is None or not s.text.strip() or (m.human_visible and not args.all):
                continue
            size = f"{m.size_px:.1f}" if m.size_px is not None else "-"
            print(f"  {s.text[:40]!r:<42} {s.source:<10} {size:>7} {m.ink_ratio * 100:>6.1f} "
                  f"{m.ink_contrast:>6.2f} {_flags(m):>5}  {'yes' if m.human_visible else 'NO'}")
        print(f"  hidden segments: {len(res.hidden_segments)}")
        for seg in res.hidden_segments:
            print(f"   - p{seg.page} [{seg.source}] {seg.reason}: {seg.text[:80]!r}")
        print("  timings: " + ", ".join(f"{k}={v * 1000:.0f}ms" for k, v in res.timings.items()))
        if args.debug_dir:
            for p in save_debug_overlays(res, args.debug_dir, pdf.stem):
                print(f"  debug png: {p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
