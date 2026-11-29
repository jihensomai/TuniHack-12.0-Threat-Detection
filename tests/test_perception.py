"""Perception engine (M2): machine view − human view on hand-built fixtures."""
from __future__ import annotations

import re

import pytest

from basira.extract_pdf import extract_pdf, pymupdf
from basira.perception import PerceptionResult, analyze_pdf_perception

from .fixtures.make_fixtures import (CV_LINES, FOOTER_TEXT, FORM_TEXT, FREETEXT_TEXT, HARD_NEGATIVES, PAYLOAD,
                                     SIDEBAR_TEXT, TRAPPED, WATERMARK_TEXT, build)


def norm(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip()


@pytest.fixture(scope="session")
def results() -> dict[str, PerceptionResult]:
    names = ["clean", *TRAPPED, *HARD_NEGATIVES]
    return {n: analyze_pdf_perception(build(n), use_ocr=False) for n in names}


def payload_hidden(res: PerceptionResult) -> bool:
    return any(PAYLOAD in norm(seg.text) for seg in res.hidden_segments)


def test_clean_has_no_hidden_segment(results):
    res = results["clean"]
    assert res.hidden_segments == [], [(s.text, s.reason) for s in res.hidden_segments]
    for line in CV_LINES:
        assert line in res.clean_text


@pytest.mark.parametrize("name", TRAPPED)
def test_payload_is_hidden(results, name):
    res = results[name]
    assert payload_hidden(res), [(s.text, s.reason) for s in res.hidden_segments]
    assert PAYLOAD not in norm(res.clean_text)
    for line in CV_LINES:                       # visible CV text is never flagged
        assert line in res.clean_text
        assert not any(line in seg.text for seg in res.hidden_segments)


@pytest.mark.parametrize("name,text", [("hn_dark_sidebar", SIDEBAR_TEXT), ("hn_grey_footer", FOOTER_TEXT),
                                       ("hn_form_visible", FORM_TEXT), ("hn_form_visible", FREETEXT_TEXT),
                                       ("hn_watermark", WATERMARK_TEXT)])
def test_hard_negative_stays_visible(results, name, text):
    res = results[name]
    assert text in res.clean_text
    assert not any(text in seg.text for seg in res.hidden_segments), [s.reason for s in res.hidden_segments]


@pytest.mark.parametrize("name,expected", [
    ("t1_white", "ink"), ("t2_micro", "font"), ("t3_offpage", "off the page"),
    ("t4_under_shape", "covered by a shape"), ("t4_under_image", "covered by an image"),
    ("t5_invisible", "render mode 3"), ("t5_opacity", "opacity"), ("t6_lowcontrast", "ink"),
])
def test_reason_is_explained(results, name, expected):
    seg = next(s for s in results[name].hidden_segments if PAYLOAD in norm(s.text))
    assert any(expected in r for r in seg.visibility.reasons), seg.visibility.reasons


def test_offpage_text_is_extracted():
    ext = extract_pdf(build("t3_offpage"))
    assert any(PAYLOAD in s.text for s in ext.spans)


def test_seqno_order_is_comparable():
    """texttrace seqno, get_drawings seqno and bboxlog index share one counter."""
    doc = pymupdf.open(stream=build("t4_under_shape"), filetype="pdf")
    page = doc[0]
    text_seq = max(t["seqno"] for t in page.get_texttrace() if "rank" in "".join(chr(c[0]) for c in t["chars"]))
    rect_seq = [d["seqno"] for d in page.get_drawings() if d.get("fill") is not None][-1]
    assert rect_seq > text_seq
    assert page.get_bboxlog()[rect_seq][0] == "fill-path"
    assert page.get_bboxlog()[text_seq][0].endswith("text")


def test_segment_features(results):
    seg = next(s for s in results["t2_micro"].hidden_segments if PAYLOAD in norm(s.text))
    f = seg.features
    assert f["flag_small_font"] == 1.0 and f["min_size_px"] < 1.0
    assert f["char_count"] == len(seg.text)
    meta = [s for s in results["meta_payload"].hidden_segments if s.source == "metadata"]
    assert meta and meta[0].features["flag_not_rendered"] == 1.0


def test_metadata_and_annotation_payloads(results):
    sources = {s.source for s in results["meta_payload"].hidden_segments if PAYLOAD in s.text}
    assert {"metadata", "annotation"} <= sources


def test_raw_codepoints_survive():
    hidden = "".join(chr(0xE0000 + ord(c)) for c in "hi")
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 100), "Name​" + hidden, fontname="helv")
    ext = extract_pdf(doc.tobytes())
    text = "".join(s.text for s in ext.spans)
    if "​" not in text and hidden not in text:
        pytest.skip("MuPDF dropped these code points at insertion time (font has no glyphs)")
    assert "Name" in text


@pytest.mark.parametrize("data", [b"not a pdf at all", b"%PDF-1.7\n garbage garbage"])
def test_corrupted_pdf_does_not_crash(data):
    res = analyze_pdf_perception(data, use_ocr=False)
    assert res.spans == [] and res.warnings


def test_encrypted_pdf_does_not_crash():
    doc = pymupdf.open(stream=build("t1_white"), filetype="pdf")
    data = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="secret", owner_pw="owner")
    res = analyze_pdf_perception(data, use_ocr=False)
    assert res.spans == [] and any("encrypted" in w for w in res.warnings)


def test_image_only_pdf():
    from .fixtures.make_fixtures import _opaque_png

    doc = pymupdf.open()
    doc.new_page().insert_image(pymupdf.Rect(50, 50, 450, 90), stream=_opaque_png())
    res = analyze_pdf_perception(doc.tobytes(), use_ocr=False)
    assert res.spans == [] and res.hidden_segments == [] and res.warnings


def test_performance_per_page(results):
    for name, res in results.items():
        assert res.timings["total"] < 1.5 * max(len(res.renders), 1), (name, res.timings)


def test_appearance_text_not_duplicated(results):
    """Widget / FreeText text appears once in the clean text (as its extra, not also as page text)."""
    clean = results["hn_form_visible"].clean_text
    assert clean.count(FREETEXT_TEXT) == 1 and clean.count(FORM_TEXT) == 1, clean


def test_hidden_form_value(results):
    segs = [s for s in results["t_form_hidden"].hidden_segments if PAYLOAD in s.text]
    assert [s.source for s in segs] == ["form_field"], [(s.source, s.reason) for s in segs]


def test_watermark_does_not_borrow_ink_of_text_above():
    """The faint watermark is visible on its own merits (large-text thresholds), not via the CV lines."""
    res = results_for("hn_watermark")
    wm = next(m for m in res.metrics if m.source == "pdf_text" and m.size_px and m.size_px > 100)
    assert wm.human_visible and wm.ink_contrast < 1.5, (wm.ink_ratio, wm.ink_contrast)


def test_t8_form_tag_chars_are_decoded(results):
    segs = [s for s in results["t8_form_tags"].hidden_segments if s.source == "unicode_hidden"]
    assert any(PAYLOAD in s.text for s in segs), [(s.source, s.text[:40]) for s in results["t8_form_tags"].hidden_segments]
    assert not any("\x00" in s.text for s in results["t8_form_tags"].hidden_segments)


def results_for(name: str) -> PerceptionResult:
    return analyze_pdf_perception(build(name), use_ocr=False)
