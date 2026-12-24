import base64
import subprocess
import time
from types import SimpleNamespace

import pytest

from qa_job_bot import outline_ocr as ocr
from qa_job_bot.document_errors import DocumentFileError


def word(text, left, score=90, line=1):
    return f"5\t1\t1\t1\t{line}\t1\t{left}\t0\t30\t20\t{score}\t{text}\n"


def test_columns_in_header_do_not_merge_and_punctuation_is_not_a_fact():
    data = (
        word("Name", 10)
        + word("Account", 350)
        + word("Name", 390)
        + word("", 0, line=2)
        + word("-", 0, line=3)
    )
    assert ocr._read_lines(data, 500) == (["Name", "Account Name"], 90)


def test_narrow_gap_in_uppercase_outlines_keeps_the_word_together():
    data = word("EXA", 10) + word("MPLE", 43) + word("NAME", 80)
    assert ocr._read_lines(data, 500) == (["EXAMPLE NAME"], 90)
    data = word("DATA", 10) + word("TEAM", 44) + word("API", 85)
    assert ocr._read_lines(data, 500) == (["DATA TEAM API"], 90)


def test_ocr_uses_language_fallback_and_does_not_send_environment(monkeypatch):
    calls = []
    monkeypatch.setattr(ocr.shutil, "which", lambda *args, **kwargs: "/usr/bin/tesseract")
    monkeypatch.setenv("SECRET", "sentinel")

    def recognize(command, **options):
        calls.append(command[4])
        assert options["input"] == b"image" and "SECRET" not in options["env"]
        assert 0 < options["timeout"] <= 6
        text = "Тест" if len(calls) == 2 else "Test"
        return SimpleNamespace(stdout=(word(text, 10, 45 * len(calls)) * 3).encode())

    monkeypatch.setattr(ocr.subprocess, "run", recognize)
    assert ocr._page_lines(b"image", 500, time.monotonic() + 5) == ["Тест Тест Тест"]
    assert calls == ["eng", "rus+ukr+eng"]


@pytest.mark.parametrize("available", [False, True])
def test_missing_or_failed_ocr_is_unavailable(monkeypatch, available):
    monkeypatch.setattr(ocr.shutil, "which", lambda *args, **kwargs: "local" if available else None)

    def fail(*args, **kwargs):
        raise subprocess.CalledProcessError(1, "local")

    monkeypatch.setattr(ocr.subprocess, "run", fail)
    with pytest.raises(DocumentFileError) as failure:
        ocr._page_lines(b"image", 500, time.monotonic() + 5)
    assert failure.value.code == "ocr_unavailable"


@pytest.mark.parametrize("score", [0, 69, "bad", "nan", 101])
def test_bad_or_low_confidence_text_cannot_produce_a_draft(monkeypatch, score):
    monkeypatch.setattr(ocr, "_recognize", lambda *args: word("Example", 1, score) * 3)
    with pytest.raises(DocumentFileError) as failure:
        ocr._page_lines(b"image", 500, time.monotonic() + 5)
    assert failure.value.code == ("pdf_ocr_unreadable" if score in (0, 69) else "ocr_unavailable")


def test_ocr_keeps_complete_page_and_text_limits(monkeypatch):
    page = {"width": 500, "image_base64": base64.b64encode(b"image").decode()}
    payload = {"reference": {"page_count": 2}, "ocr_pages": [page]}
    with pytest.raises(DocumentFileError, match="page count"):
        ocr.recognize_outline_pdf(payload, 0, 20)
    payload["ocr_pages"].append(page)
    monkeypatch.setattr(ocr, "_page_lines", lambda *args: ["- Engineer"])
    assert ocr.recognize_outline_pdf(payload, 0, 21)["facts"][1]["kind"] == "bullet"
    with pytest.raises(DocumentFileError, match="Too much"):
        ocr.recognize_outline_pdf(payload, 0, 20)
    monkeypatch.setattr(ocr, "_page_lines", lambda *args: ["Example"] * 251)
    with pytest.raises(DocumentFileError, match="Too much"):
        ocr.recognize_outline_pdf(payload, 0, 100000)
