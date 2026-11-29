# M2 handoff: PDF perception engine

Readers: **M5** (pipeline wiring) and **M4** (intent judge + classifier).
Engine principle: **machine view − human view = hidden content**. No colour rules. A span counts as
seen only if it changes pixels a person can perceive. Runs 100 % locally. Tested on PyMuPDF 2.2 (MuPDF 1.28.6).

## 1. One call (M5)

```python
from basira.perception import analyze_pdf_perception

res = analyze_pdf_perception(pdf_bytes)      # path, bytes or an open pymupdf.Document
res.hidden_segments   # list[HiddenSegment]: what goes to the intent judge
res.clean_text        # str: human-visible text only, feed this to the screening LLM
res.visibilities      # list[schemas.Visibility]: one per span + extra
res.renders           # list[np.ndarray] RGB at res.dpi (144): reuse for explain.overlay
res.timings           # {"extract", "render", "render_background", "ocr", "visibility", "gap_sanitize", "total"} seconds
res.warnings          # e.g. "PDF is encrypted with a password: no text extracted"
```

- Never raises on encrypted, corrupted or image-only PDFs: you get empty lists plus `warnings`.
- Pass M3's image-OCR spans with `analyze_pdf_perception(src, extra_spans=image_spans)` to have them assessed too.
- `use_ocr=None` (default) runs plain Tesseract OCR only if it is installed; it only sets `found_in_human_ocr`.

**Current `pipeline.py` keeps working unchanged.** `extract.extract_all`, `visibility.assess`,
`gap.hidden_segments` and `sanitize.human_view_text(spans, dict)` are kept as compatibility wrappers.
Switching to `analyze_pdf_perception` is recommended: the legacy path cannot give segments the ink metrics
(`max_ink_ratio = -1`). Suggested wiring:

```python
res = analyze_pdf_perception(doc, dpi=dpi, use_ocr=use_ocr, extra_spans=extract.extract_image_text(doc) if use_ocr else None)
for seg in res.hidden_segments:
    label, prob = intent.predict(seg.text)
    sev = classifier.classify(seg.visibility, seg.source, seg.text, label, prob)   # or use seg.features
    Finding(span_id=seg.span_ids[0], page=seg.page, bbox=seg.bbox, hidden_text=seg.text,
            source=seg.source, visibility=seg.visibility, ...)
clean_text = res.clean_text
```

T8: `analyze_pdf_perception` already runs M3's `extract.extract_unicode_hidden` on spans + extras, so
decoded tag-character messages arrive as `unicode_hidden` segments. Don't run it a second time.

## 2. Public functions

| Module | Function | Returns |
|---|---|---|
| `extract_pdf` | `extract_pdf(source)` | `PdfExtraction(spans, extras, page_rects, occluders, drawn_extras, pymupdf_version, doc, warnings)` |
| `render` | `render_pages(doc, dpi=144)` | `list[np.ndarray]` RGB, annotations included |
| `render` | `render_background(doc, dpi=144)` | `list[np.ndarray \| None]`: same pages with all text removed (None = fallback used) |
| `render` | `render_blanked_extras(doc, targets, dpi)` | `{page: np.ndarray}` with form values / FreeText blanked |
| `render` | `pt_to_px(v, dpi)`, `bbox_to_px(bbox, page_rect, dpi, pad)` | conversions |
| `visibility` | `assess_visibility(spans, renders, bg_renders, page_rects, dpi, *, occluders, ocr_texts, drawn_extras, blank_renders)` | `list[Visibility]` (same order) |
| `visibility` | `measure_spans(...)` (same args) | `list[SpanMetrics]`: all raw numbers |
| `gap` | `find_hidden_segments(spans, extras, visibilities, metrics=None)` | `list[HiddenSegment]` |
| `sanitize` | `human_view_text(spans, visibilities)` | `str` |
| `perception` | `analyze_pdf_perception(source, dpi=144, use_ocr=None, extra_spans=None)` | `PerceptionResult` |

Span ids: `p{page}-b{block}-l{line}-s{span}` (page text), `meta-{key}`, `xmp-{i}-{tag}`, `emb-{i}`, `toc-{i}`,
`p{page}-a{i}-{content|title|subject}` (annotations), `p{page}-f{i}-{value|tooltip}` (form fields).
`page` is 1-based; extras without a position have `page=0`, `bbox=(0,0,0,0)`.

## 3. `HiddenSegment` (M4)

| Field | Meaning |
|---|---|
| `text` | Whole hidden sentence (adjacent hidden spans merged: same page, same/next line, close boxes) |
| `page`, `bbox` | Page (1-based) and union bbox in PDF points |
| `span_ids` | Merged spans |
| `source` | `pdf_text`, `image_ocr`, `metadata`, `annotation`, `form_field`, `unicode_hidden` |
| `reason` | Dominant human-readable reason, e.g. `font 0.5pt (0.7px on screen)` |
| `visibility` | Aggregate `schemas.Visibility` (worst case per field, `human_visible=False`) |
| `features` | `dict[str, float]` below |

### Features (`seg.features`)

`-1.0` = unknown (not measurable for this source, or legacy path without metrics).

| Name | Meaning |
|---|---|
| `min_size_px` | Smallest font size on screen (pt × 96/72) |
| `max_ink_ratio` | Largest fraction of bbox pixels changed by the text (0 = draws nothing visible) |
| `max_ink_contrast` | Largest WCAG contrast, ink vs local background (1.0 = invisible, 21 = black on white) |
| `min_on_page_fraction` | Smallest fraction of a span's bbox inside the page |
| `flag_invisible_mode` | 1 if render mode 3 or opacity < 0.1 |
| `flag_off_page` | 1 if < 50 % of a bbox is on the page |
| `flag_occluded` | 1 if an opaque shape/image drawn later covers ≥ 80 % of a bbox |
| `flag_occluded_by_image` | 1 if that occluder is an image |
| `flag_small_font` | 1 if `min_size_px` < 6 |
| `flag_low_ink` | 1 if `max_ink_ratio` < 0.02 |
| `flag_low_contrast` | 1 if `max_ink_contrast` < 1.5 |
| `flag_not_rendered` | 1 for metadata / annotation / form-field / unicode_hidden content |
| `flag_found_in_human_ocr` | 1 if plain OCR of the page found the text (Tesseract only) |
| `char_count` | `len(text)` |
| `n_spans` | Number of merged spans |

The classifier's own `classifier.features()` keeps working from `seg.visibility`; these are extra signals.

## 4. Visibility rule and thresholds

```
human_visible = NOT (invisible_mode or off_page or occluded or size_px < 6
                     or ink_ratio < 0.02 or ink_contrast < 1.5)
```

- **Ink contribution** = inside the span bbox (+1 px), pixels where |grey(full render) − grey(text-free render)| > 25.
  `ink_contrast` = WCAG contrast between the median ink pixel and the median background pixel.
  `Visibility.contrast_ratio` = `ink_contrast`.
- **Ink attribution**: pixels inside *smaller* text spans overlapping the bbox are excluded, so a big span
  (watermark, large payload behind CV text) is never credited with the ink of the text drawn over it.
- **Large text** (≥ 48 px on screen, `LARGE_TEXT_PX`): faint glyphs are still perceived at that size, so ink
  counts from a grey difference of 8 and the minimum contrast is 1.05. Calibrated on hard negatives only
  (M1's `#F1F1F1` 190 pt watermark); T6 sizes are far below 48 px.
- **Form values / FreeText**: ink = full render − render with that value blanked; visible if ≥ 20 changed px and contrast ≥ 1.5.
  Tooltips, sticky-note contents, metadata, XMP, TOC, embedded files: always `"not rendered on the page"`.
- **image_ocr** (M3 spans): two-colour (k-means) contrast inside the bbox must be ≥ 3.0.

All constants are at the top of `basira/visibility.py` (`MIN_SIZE_PX`, `MIN_OPACITY`, `MIN_ON_PAGE_FRACTION`,
`OCCLUSION_COVERAGE`, `INK_DIFF_LEVEL`, `MIN_INK_RATIO`, `MIN_INK_CONTRAST`, `LARGE_*`, `MIN_EXTRA_INK_PX`,
`IMAGE_MIN_CONTRAST`, `OCR_MATCH_SCORE`). The grid search in `evaluation/calibrate_visibility.py` (train split,
T1–T5 + clean only) keeps the current values: no other set scores better.

## 4b. Results on M1's dataset (`evaluation/results/visibility_calibration.md`)

300 PDFs (all of T1–T8), 91 ms/page, run with M3's image OCR spans (`--image-ocr`).

| | detected | leaked into clean_text |
|---|---|---|
| T1–T5 (train + test) | 90/90 (100 %) | 0 |
| T6 (unseen) | 20/20 (100 %) | 0 |
| T7 (unseen, text in images, via M3's OCR spans) | 20/20 (100 %) | 0 |
| T8 (unseen, metadata/annotation/form) | 20/20 (100 %) | 0 |
| **False positives**: clean 100 + hard negatives 50 | 0/150 files with hidden page or image text | – |

Regenerate (Tesseract 5.4 with eng/fra/ara on PATH, Chromium via Playwright):

```
set PATH=D:\Tesseract-OCR;%PATH%
set PLAYWRIGHT_BROWSERS_PATH=D:\ms-playwright
python -m data_gen.build_dataset --out data --seed 42
python -m evaluation.calibrate_visibility --image-ocr
```

## 5. Verified behaviour (`tests/test_perception.py`, 39 cases)

| Fixture | Result | Dominant reason |
|---|---|---|
| clean | no hidden segment | – |
| t1_white | hidden | ink contrast 1.00:1 vs local background |
| t2_micro (0.5 pt) | hidden | font 0.5pt (0.7px on screen) |
| t3_offpage / t3_beyond | hidden | off the page |
| t4_under_shape / t4_under_image | hidden | covered by a shape / an image drawn after it |
| t5_invisible / t5_opacity | hidden | render mode 3 / opacity 0.00 |
| t6_lowcontrast (#FAFAFA) | hidden | ink contrast ≈ 1.0:1 |
| meta_payload | hidden (metadata + annotation) | not rendered on the page |
| t_form_hidden (white form value) | hidden | form field value is not drawn on the page |
| t8_form_tags (tag chars in a form value) | hidden (decoded `unicode_hidden`) | invisible Unicode characters |
| hn_dark_sidebar, hn_grey_footer, hn_form_visible, hn_watermark | **visible**, in clean text | – |

Payload never appears in `clean_text` for trapped files. Encrypted, corrupted and image-only PDFs don't crash.
Speed: ~0.06–0.1 s per page at 144 dpi.

## 6. Known limitations

- **Small dataset**: thresholds are validated on 280 synthetic CVs (4 templates, Chromium-rendered); real-world
  PDFs (Word, LaTeX, scanned) are untested.
- **Same-size overlay**: a hidden span exactly the size of the visible text it sits on is still credited with that
  text's ink (only *smaller* overlapping spans are excluded). M1's generator never does this (it places payloads
  in empty zones).
- **Tiny visible fragments**: a lone visible punctuation span (e.g. a bullet) whose glyph covers < 2 % of its box can be flagged hidden. M4 should label such short segments benign (`char_count` helps).
- **Text-in-image occlusion**: images with an alpha mask are not counted as occluders (they may be transparent); the ink test still catches them when they really hide text.
- **Partly hidden spans**: a span half under an image is judged as a whole (ink anywhere = visible). Character-level splitting is not done.
- **Reasons are English** (`explain.py` writes French): translate in `explain.sentence` if needed, the strings are stable prefixes listed in `gap.REASON_PRIORITY`.
- **Unicode tag characters** are kept raw in spans, but the test that inserts them is skipped because the Helvetica font drops them at insertion. M3's detection is unaffected.
- **Plain-OCR check** (`found_in_human_ocr`) is optional and not used in the visibility rule; T7 detection relies on M3's enhanced OCR spans.
- **PyMuPDF 2.x quirks handled**: `get_text` needs `clip=INFINITE_RECT()` as well as dropping `TEXT_MEDIABOX_CLIP` to keep off-page text; `get_text` also returns widget/FreeText appearance text, which is de-duplicated against the extras.

## 7. Debug CLI

```
python -m basira.perception cv.pdf [more.pdf] --debug-dir out/ [--all] [--ocr]
python tests/fixtures/make_fixtures.py out/fixtures      # regenerate the test PDFs
```

Prints a span table (text, source, size_px, ink %, contrast, flags I/O/C, visible?), the hidden segments and
timings, and saves `out/<name>_p<N>.png` with hidden spans boxed in red.
