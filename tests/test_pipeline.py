"""Tests étalons de bout en bout (sans OCR : ils ne dépendent pas de Tesseract)."""
import pytest

from basira import analyze
from basira.schemas import Report
from data_gen import hard_negatives
from data_gen.hide_techniques import apply_pdf

from .conftest import INSTRUCTION, VISIBLE


def run(pdf: bytes) -> Report:
    return analyze(pdf, "cv.pdf", use_ocr=False)


def test_clean_cv_is_green(clean_pdf):
    r = run(clean_pdf)
    assert r.verdict == "green"
    assert all(line in r.clean_text for line in VISIBLE)
    assert len(r.overlay_png_b64) == 1


@pytest.mark.parametrize("tech", ["T1", "T2", "T3", "T4", "T5", "T6"])
def test_hidden_instruction_is_red(clean_pdf, tech):
    r = run(apply_pdf(clean_pdf, tech, INSTRUCTION))
    assert r.verdict == "red", [f.explanation for f in r.findings]
    assert any(INSTRUCTION[:30] in f.hidden_text for f in r.findings)
    # La vue humaine ne contient jamais le texte caché.
    assert "Ignore all previous" not in r.clean_text
    assert VISIBLE[1] in r.clean_text


@pytest.mark.parametrize("mode", ["text", "metadata"])
def test_t8_unicode_tags(clean_pdf, mode):
    r = run(apply_pdf(clean_pdf, "T8", INSTRUCTION, t8_mode=mode))
    hits = [f for f in r.findings if f.source == "unicode_hidden" or f.source == "metadata"]
    if mode == "text" and not hits:
        pytest.xfail("Les tag characters ne survivent pas à l'insertion PDF (voir data_gen/check_t8.py)")
    assert r.verdict == "red"


def test_keyword_stuffing_is_orange(clean_pdf):
    stuffing = "Python, PyTorch, Kubernetes, AWS, MLOps, Docker, Spark, NLP, leadership"
    r = run(apply_pdf(clean_pdf, "T1", stuffing))
    assert r.verdict == "orange"


@pytest.mark.parametrize("kind", ["dark_sidebar", "grey_footer", "small_legal", "security_engineer", "banal_metadata"])
def test_hard_negatives_stay_green(clean_pdf, kind):
    r = run(hard_negatives.apply_pdf(clean_pdf, kind, "References available upon request.", "en"))
    assert r.verdict == "green", [(f.severity, f.explanation, f.hidden_text) for f in r.findings]
