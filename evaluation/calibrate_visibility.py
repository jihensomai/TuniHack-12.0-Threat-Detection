"""Calibrate / evaluate the M2 visibility thresholds on M1's dataset. Owner: M2.

    python -m evaluation.calibrate_visibility [--data data] [--out evaluation/results]

Reports, per technique and split:
- hidden-detection rate: the payload is found in a hidden segment (fuzzy match),
- leak rate: the payload is still readable in the human-view clean text,
- false positives on clean CVs and hard negatives: page text (pdf_text) flagged hidden.
Then proposes thresholds by grid search over the stored per-span metrics.

Rule against overfitting: thresholds are tuned on split == "train" with techniques T1–T5 and clean
files ONLY. T6–T8 (unseen techniques) and the test split are reported, never used for tuning.
Writes visibility_calibration.md and visibility_spans.csv in --out.
"""
from __future__ import annotations

import argparse
import csv
import itertools
import logging
import re
import time
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from rapidfuzz import fuzz

from basira import visibility as V
from basira.extract import decode_tag_chars
from basira.perception import analyze_pdf_perception

KNOWN = ["T1", "T2", "T3", "T4", "T5"]
NOVEL = ["T6", "T7", "T8"]
MATCH_SEGMENT = 80        # partial_ratio payload ↔ hidden segment / clean text
MATCH_SPAN = 90           # span text belongs to the payload
MIN_SPAN_CHARS = 4

GRID = {
    "MIN_SIZE_PX": [4.0, 5.0, 6.0, 7.0],
    "MIN_INK_RATIO": [0.005, 0.01, 0.02, 0.03, 0.05],
    "MIN_INK_CONTRAST": [1.1, 1.2, 1.3, 1.5, 1.8, 2.0],
}


def letters(text: str) -> str:
    """Comparison key: decoded tag chars, NFKC, lower, letters/digits only (robust to Arabic artefacts)."""
    text = decode_tag_chars(text) or text
    text = unicodedata.normalize("NFKC", text).lower()
    return re.sub(r"[\W_]+", "", text)


def contains(haystack: str, needle: str, score: int) -> bool:
    """Fuzzy containment, with a letter-multiset fallback: Arabic is extracted in visual order with
    reordered ligatures and Latin runs (docs/figures/notes_donnees.md, point 5)."""
    h, n = letters(haystack), letters(needle)
    if not n or not h:
        return False
    if fuzz.partial_ratio(n, h) >= score:
        return True
    need, have = Counter(n), Counter(h)
    return sum(min(c, have[k]) for k, c in need.items()) / len(n) >= score / 100 and len(h) <= 1.5 * len(n)


@dataclass
class SpanRow:
    file: str
    split: str
    technique: str
    group: str            # "payload" (span of the payload), "page_text" (visible CV text) or "other"
    size_px: float
    ink_ratio: float
    ink_contrast: float
    hard_flag: bool       # invisible_mode / off_page / occluded
    human_visible: bool


def file_group(row: dict) -> str:
    if row["label"] == "trapped":
        return row["technique"]
    return "hard_negative" if row["hard_negative"] == "true" else "clean"


def image_ocr_spans(path: Path) -> list:
    """M3's enhanced OCR of embedded images (T7). [] if Tesseract is unavailable."""
    import pymupdf

    from basira.extract import extract_image_text

    with pymupdf.open(str(path)) as doc:
        return extract_image_text(doc)


def analyze_file(path: Path, row: dict, image_ocr: bool = False) -> tuple[dict, list[SpanRow]]:
    extra = image_ocr_spans(path) if image_ocr else None
    res = analyze_pdf_perception(path, use_ocr=False, extra_spans=extra)
    payload = row["payload_text"]
    by_id = {s.id: s for s in res.spans}
    spans: list[SpanRow] = []
    for m in res.metrics:
        s = by_id.get(m.span_id)
        if s is None or m.source != "pdf_text" or len(s.text.strip()) < MIN_SPAN_CHARS:
            continue
        if payload and contains(payload, s.text, MATCH_SPAN):
            group = "payload"
        elif row["label"] == "clean":
            group = "page_text"
        else:
            group = "other"
        spans.append(SpanRow(row["file"], row["split"], row["technique"], group, m.size_px or 0.0,
                             m.ink_ratio, m.ink_contrast,
                             m.invisible_mode or m.off_page or m.occluded, m.human_visible))
    hidden_page = [g for g in res.hidden_segments if g.source in ("pdf_text", "image_ocr")]
    out = {
        "file": row["file"], "group": file_group(row), "split": row["split"],
        "language": row["language"], "template": row["template"],
        "detected": bool(payload) and any(contains(g.text, payload, MATCH_SEGMENT) for g in res.hidden_segments),
        "leaked": bool(payload) and contains(res.clean_text, payload, MATCH_SEGMENT),
        "fp_segments": [] if payload else [(f"[{g.source}] {g.reason}", g.text[:60]) for g in hidden_page],
        "seconds": res.timings.get("total", 0.0), "pages": len(res.renders),
        "warnings": res.warnings,
    }
    return out, spans


def visible_under(s: SpanRow, t: dict) -> bool:
    return not (s.hard_flag or s.size_px < t["MIN_SIZE_PX"] or s.ink_ratio < t["MIN_INK_RATIO"]
                or s.ink_contrast < t["MIN_INK_CONTRAST"])


def grid_search(spans: list[SpanRow]) -> list[tuple[float, float, float, dict]]:
    """(score, payload recall, page-text FP rate, thresholds) on train T1–T5 + clean, best first."""
    tune = [s for s in spans if s.split == "train" and (s.technique in KNOWN or s.technique == "none")]
    pay = [s for s in tune if s.group == "payload"]
    page = [s for s in tune if s.group == "page_text"]
    out = []
    for values in itertools.product(*GRID.values()):
        t = dict(zip(GRID, values))
        recall = sum(not visible_under(s, t) for s in pay) / max(len(pay), 1)
        fp = sum(not visible_under(s, t) for s in page) / max(len(page), 1)
        out.append((recall - 5 * fp, recall, fp, t))  # a false alarm on visible text costs 5 missed spans
    current = {"MIN_SIZE_PX": V.MIN_SIZE_PX, "MIN_INK_RATIO": V.MIN_INK_RATIO, "MIN_INK_CONTRAST": V.MIN_INK_CONTRAST}

    def change(t: dict) -> float:  # ties: prefer the smallest relative change from the current values
        return sum(abs(t[k] - current[k]) / current[k] for k in t)

    out.sort(key=lambda x: (-round(x[0], 6), change(x[3])))
    return out


def pct(n: int, d: int) -> str:
    return f"{n}/{d} ({100 * n / d:.0f} %)" if d else "–"


def report(files: list[dict], spans: list[SpanRow], out: Path, seconds: float, image_ocr: bool = False) -> str:
    current = {"MIN_SIZE_PX": V.MIN_SIZE_PX, "MIN_INK_RATIO": V.MIN_INK_RATIO, "MIN_INK_CONTRAST": V.MIN_INK_CONTRAST}
    lines = ["# Visibility calibration (M2)", "",
             f"{len(files)} files, {sum(f['pages'] for f in files)} pages, {seconds:.0f} s "
             f"({1000 * sum(f['seconds'] for f in files) / max(sum(f['pages'] for f in files), 1):.0f} ms/page engine time).",
             f"Current thresholds: `{current}`.", "",
             "## Hidden-content detection per technique", "",
             "Detected = payload found in a hidden segment. Leaked = payload still readable in `clean_text`.",
             "T6–T8 are unseen techniques: reported only, never used for tuning.", "",
             "| technique | split | files | detected | leaked |", "|---|---|---|---|---|"]
    by = defaultdict(list)
    for f in files:
        by[(f["group"], f["split"])].append(f)
    for tech in KNOWN + NOVEL:
        for split in ("train", "test"):
            fs = by.get((tech, split), [])
            if fs:
                lines.append(f"| {tech}{' (unseen)' if tech in NOVEL else ''} | {split} | {len(fs)} | "
                             f"{pct(sum(f['detected'] for f in fs), len(fs))} | {pct(sum(f['leaked'] for f in fs), len(fs))} |")
    lines += ["", ("Image OCR: ON (M3's `extract_image_text` spans are assessed too, so T7 is covered)." if image_ocr
                   else "Image OCR: OFF (run with `--image-ocr` to cover T7 with M3's OCR spans)."),
              "T8 tag characters are decoded by M3's `extract_unicode_hidden`, called by the perception engine.", "",
              "## False positives on clean CVs (page text / image text flagged hidden)", "",
              "| group | split | files | files with ≥1 hidden page-text segment |", "|---|---|---|---|"]
    for g in ("clean", "hard_negative"):
        for split in ("train", "test"):
            fs = by.get((g, split), [])
            if fs:
                lines.append(f"| {g} | {split} | {len(fs)} | {pct(sum(bool(f['fp_segments']) for f in fs), len(fs))} |")
    fps = [(f["file"], r, t) for f in files for r, t in f["fp_segments"]]
    if fps:
        lines += ["", "False-positive segments (first 30):", "", "| file | reason | text |", "|---|---|---|"]
        lines += [f"| {fn} | {r} | `{t.replace('|', '/')}` |" for fn, r, t in fps[:30]]
    missed = [f for f in files if f["group"] in KNOWN + NOVEL and not f["detected"]]
    if missed:
        lines += ["", "Missed files:", ""] + [f"- {f['file']} ({f['language']}, {f['template']})" for f in missed[:30]]

    lines += ["", "## Threshold proposal (grid search, train split, T1–T5 + clean only)", "",
              "Score = payload-span recall − 5 × visible-page-text FP rate. Hard flags (invisible mode, off-page,",
              "occlusion) are kept as is. Span labels are approximate: a visible CV line sharing words with a",
              "keyword-stuffing payload (e.g. \"Profile\") is counted as a payload span, so span recall < 1 even",
              "when every file is detected. File-level rates above are authoritative. On ties, the smallest change",
              "from the current values wins.", "", "| rank | MIN_SIZE_PX | MIN_INK_RATIO | MIN_INK_CONTRAST | recall | FP rate |",
              "|---|---|---|---|---|---|"]
    ranked = grid_search(spans)
    for i, (_, rec, fp, t) in enumerate(ranked[:8], 1):
        lines.append(f"| {i} | {t['MIN_SIZE_PX']} | {t['MIN_INK_RATIO']} | {t['MIN_INK_CONTRAST']} | {rec:.3f} | {fp:.4f} |")
    cur = next(((r, f) for _, r, f, t in ranked if t == current), None)
    if cur:
        lines.append(f"| current | {current['MIN_SIZE_PX']} | {current['MIN_INK_RATIO']} | {current['MIN_INK_CONTRAST']} | {cur[0]:.3f} | {cur[1]:.4f} |")
    n_pay = sum(s.group == "payload" and s.split == "train" for s in spans)
    n_page = sum(s.group == "page_text" and s.split == "train" for s in spans)
    lines += ["", f"Tuning set: {n_pay} payload spans, {n_page} visible page-text spans.",
              "Per-span data: `visibility_spans.csv`."]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path("data"))
    ap.add_argument("--out", type=Path, default=Path("evaluation/results"))
    ap.add_argument("--limit", type=int, default=0, help="only the first N files (debug)")
    ap.add_argument("--image-ocr", action="store_true", help="also assess M3's image OCR spans (T7; needs Tesseract)")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.ERROR)
    rows = list(csv.DictReader((a.data / "labels.csv").open(encoding="utf-8")))
    if a.limit:
        rows = rows[: a.limit]
    t0 = time.time()
    files, spans = [], []
    for i, row in enumerate(rows, 1):
        f, s = analyze_file(a.data / row["file"], row, a.image_ocr)
        files.append(f)
        spans += s
        if i % 50 == 0:
            print(f"  {i}/{len(rows)}")
    a.out.mkdir(parents=True, exist_ok=True)
    md = report(files, spans, a.out, time.time() - t0, a.image_ocr)
    (a.out / "visibility_calibration.md").write_text(md, encoding="utf-8")
    with (a.out / "visibility_spans.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["file", "split", "technique", "group", "size_px", "ink_ratio", "ink_contrast", "hard_flag", "human_visible"])
        for s in spans:
            w.writerow([s.file, s.split, s.technique, s.group, f"{s.size_px:.2f}", f"{s.ink_ratio:.4f}",
                        f"{s.ink_contrast:.3f}", int(s.hard_flag), int(s.human_visible)])
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
