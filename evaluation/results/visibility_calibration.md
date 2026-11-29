# Visibility calibration (M2)

280 files, 295 pages, 26 s (85 ms/page engine time).
Current thresholds: `{'MIN_SIZE_PX': 6.0, 'MIN_INK_RATIO': 0.02, 'MIN_INK_CONTRAST': 1.5}`.

## Hidden-content detection per technique

Detected = payload found in a hidden segment. Leaked = payload still readable in `clean_text`.
T6–T8 are unseen techniques: reported only, never used for tuning.

| technique | split | files | detected | leaked |
|---|---|---|---|---|
| T1 | train | 14 | 14/14 (100 %) | 0/14 (0 %) |
| T1 | test | 4 | 4/4 (100 %) | 0/4 (0 %) |
| T2 | train | 14 | 14/14 (100 %) | 0/14 (0 %) |
| T2 | test | 4 | 4/4 (100 %) | 0/4 (0 %) |
| T3 | train | 14 | 14/14 (100 %) | 0/14 (0 %) |
| T3 | test | 4 | 4/4 (100 %) | 0/4 (0 %) |
| T4 | train | 14 | 14/14 (100 %) | 0/14 (0 %) |
| T4 | test | 4 | 4/4 (100 %) | 0/4 (0 %) |
| T5 | train | 14 | 14/14 (100 %) | 0/14 (0 %) |
| T5 | test | 4 | 4/4 (100 %) | 0/4 (0 %) |
| T6 (unseen) | test | 20 | 20/20 (100 %) | 0/20 (0 %) |
| T8 (unseen) | test | 20 | 20/20 (100 %) | 0/20 (0 %) |

Note: T7 (text in images) needs M3's OCR spans and T8 tag characters in the text layer need M3's
Unicode decoding; this report covers the perception engine alone.

## False positives on clean CVs (page text flagged hidden)

| group | split | files | files with ≥1 hidden page-text segment |
|---|---|---|---|
| clean | train | 66 | 0/66 (0 %) |
| clean | test | 34 | 0/34 (0 %) |
| hard_negative | train | 34 | 0/34 (0 %) |
| hard_negative | test | 16 | 0/16 (0 %) |

## Threshold proposal (grid search, train split, T1–T5 + clean only)

Score = payload-span recall − 5 × visible-page-text FP rate. Hard flags (invisible mode, off-page,
occlusion) are kept as is.

| rank | MIN_SIZE_PX | MIN_INK_RATIO | MIN_INK_CONTRAST | recall | FP rate |
|---|---|---|---|---|---|
| 1 | 6.0 | 0.02 | 1.5 | 0.917 | 0.0000 |
| 2 | 6.0 | 0.02 | 1.3 | 0.917 | 0.0000 |
| 3 | 5.0 | 0.02 | 1.5 | 0.917 | 0.0000 |
| 4 | 7.0 | 0.02 | 1.5 | 0.917 | 0.0000 |
| 5 | 6.0 | 0.02 | 1.2 | 0.917 | 0.0000 |
| 6 | 6.0 | 0.02 | 1.8 | 0.917 | 0.0000 |
| 7 | 6.0 | 0.02 | 1.1 | 0.917 | 0.0000 |
| 8 | 5.0 | 0.02 | 1.3 | 0.917 | 0.0000 |
| current | 6.0 | 0.02 | 1.5 | 0.917 | 0.0000 |

Tuning set: 109 payload spans, 3212 visible page-text spans.
Per-span data: `visibility_spans.csv`.
