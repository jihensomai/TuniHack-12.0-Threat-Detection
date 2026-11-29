"""Point d'entrée unique du moteur : analyze(fichier) -> Report. Propriétaire : M5.

Zéro stockage : le document est traité en mémoire et n'est jamais écrit sur disque.
"""
from __future__ import annotations

import hashlib
import time
from pathlib import Path

from . import classifier, explain, extract, gap, intent, render, sanitize, visibility
from .schemas import Finding, Report, worst

ENGINE_VERSION = "0.1"


def analyze(
    data: bytes,
    filename: str = "document.pdf",
    dpi: int = render.DEFAULT_DPI,
    use_ocr: bool = True,
    with_overlay: bool = True,
) -> Report:
    t0 = time.perf_counter()
    doc = extract.open_document(data, filename)
    try:
        spans = extract.extract_all(doc, ocr_images=use_ocr)        # 👁️ vue IA
        pages = render.render_pages(doc, dpi=dpi)                     # 🖼️ rendu lecteur PDF
        vis = visibility.assess(spans, doc, pages, dpi=dpi, use_ocr=use_ocr)  # 👀 vue humaine

        findings: list[Finding] = []
        for seg in gap.hidden_segments(spans, vis):                   # 🔀 écart
            label, prob = intent.predict(seg.text)                    # 🧠 intention (passage caché seul)
            sev = classifier.classify(seg.visibility, seg.first.source, seg.text, label, prob)  # 📊
            findings.append(
                Finding(
                    span_id=seg.first.id,
                    page=seg.first.page,
                    bbox=seg.bbox,
                    hidden_text=seg.text,
                    source=seg.first.source,
                    visibility=seg.visibility,
                    intent_label=label,  # type: ignore[arg-type]
                    intent_prob=round(prob, 3),
                    severity=sev,
                    explanation=explain.sentence(seg.visibility, seg.first.source, label, prob),  # 💬
                )
            )

        return Report(
            doc_id=hashlib.sha256(data).hexdigest()[:16],
            filename=filename,
            verdict=worst([f.severity for f in findings]),
            findings=findings,
            clean_text=sanitize.human_view_text(spans, vis),          # 🧼
            overlay_png_b64=explain.overlay(pages, findings, dpi=dpi) if with_overlay else [],
            latency_ms=int((time.perf_counter() - t0) * 1000),
            engine_version=ENGINE_VERSION,
        )
    finally:
        doc.close()


def analyze_path(path: str | Path, **kwargs) -> Report:
    p = Path(path)
    return analyze(p.read_bytes(), p.name, **kwargs)


def clean(data: bytes, filename: str = "document.pdf") -> str:
    return analyze(data, filename, with_overlay=False).clean_text


if __name__ == "__main__":
    import sys

    for arg in sys.argv[1:]:
        r = analyze_path(arg, with_overlay=False)
        print(f"{r.filename}: {r.verdict.upper()} ({len(r.findings)} constat(s), {r.latency_ms} ms)")
        for f in r.findings:
            print(f"  [{f.severity}] p.{f.page} {f.explanation}\n      « {f.hidden_text[:120]} »")
