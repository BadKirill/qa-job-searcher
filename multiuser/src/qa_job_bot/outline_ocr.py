import base64
import math
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from qa_job_bot.document_errors import DocumentFileError


def _recognize(image: bytes, deadline: float, languages: str) -> str:
    binary = shutil.which(
        "tesseract",
        path=os.pathsep.join(
            [str(Path(sys.executable).parent), "/usr/bin", "/usr/local/bin", "/opt/homebrew/bin"]
        ),
    )
    if not binary:
        raise DocumentFileError("OCR unavailable", "ocr_unavailable")
    with TemporaryDirectory() as directory:
        try:
            result = subprocess.run(
                [binary, "stdin", "stdout", "-l", languages, "--dpi", "200", "tsv"],
                input=image,
                capture_output=True,
                timeout=min(6, deadline - time.monotonic()),
                cwd=directory,
                env={"OMP_THREAD_LIMIT": "1", "TMPDIR": directory},
                check=True,
            )
        except (OSError, subprocess.CalledProcessError) as error:
            raise DocumentFileError("OCR failed", "ocr_unavailable") from error
    return result.stdout.decode("utf-8")


def _read_lines(tsv: str, width: int) -> tuple[list[str], float]:
    rows = []
    previous = None
    right = 0
    previous_height = 0
    scores = []
    for row in tsv.splitlines():
        columns = row.split("\t", 11)
        if columns[0] != "5" or len(columns) != 12:
            continue
        word = columns[-1].strip()
        if not word:
            continue
        try:
            left, size, confidence = int(columns[6]), int(columns[8]), float(columns[10])
            height = int(columns[9])
        except ValueError as error:
            raise DocumentFileError("Invalid OCR result", "ocr_unavailable") from error
        if not math.isfinite(confidence) or not 0 <= confidence <= 100:
            raise DocumentFileError("Invalid OCR confidence", "ocr_unavailable")
        if any(char.isalnum() for char in word):
            scores.append(confidence)
        line = columns[2:5]
        gap = left - right
        if line != previous or gap > width * 0.08:
            rows.append([])
        elif (
            0 <= gap < min(height, previous_height) * 0.2
            and word.isalpha()
            and word.isupper()
            and rows[-1][-1].isalpha()
            and rows[-1][-1].isupper()
        ):
            word = rows[-1].pop() + word
        rows[-1].append(word)
        previous, right, previous_height = line, left + size, height
    lines = [" ".join(words) for words in rows]
    return (
        [line for line in lines if any(char.isalnum() for char in line)],
        sum(scores) / len(scores) if len(scores) >= 3 else 0,
    )


def _page_lines(image: bytes, width: int, deadline: float) -> list[str]:
    lines, score = _read_lines(_recognize(image, deadline, "eng"), width)
    if score < 85:
        mixed, mixed_score = _read_lines(_recognize(image, deadline, "rus+ukr+eng"), width)
        if mixed_score > score:
            lines, score = mixed, mixed_score
    if score < 70:
        raise DocumentFileError("Unreliable outline text", "pdf_ocr_unreadable")
    return lines


def recognize_outline_pdf(payload: dict, deadline: float, max_text: int) -> dict:
    pages = payload["ocr_pages"]
    reference = payload["reference"]
    if not 1 <= len(pages) <= 3 or len(pages) != reference["page_count"]:
        raise DocumentFileError("Invalid OCR page count", "parser_unavailable")
    facts = []
    for page_number, page in enumerate(pages, 1):
        image = base64.b64decode(page["image_base64"], validate=True)
        lines = _page_lines(image, page["width"], deadline)
        for block, line in enumerate(lines, 1):
            if len(line) > 6000 or len(facts) >= 500:
                raise DocumentFileError("Too much OCR text", "document_text_limit")
            facts.append(
                {
                    "id": f"fact-{len(facts) + 1}",
                    "text": line,
                    "source": f"page:{page_number}:block:{block}",
                    "kind": "bullet" if re.match(r"^[•+–-]\s", line) else "body",
                }
            )
    text = "\n".join(fact["text"] for fact in facts)
    if len(text) > max_text:
        raise DocumentFileError("Too much OCR text", "document_text_limit")
    return {
        "ocr": True,
        "reference": reference,
        "extracted_text": text,
        "facts": facts,
        "style": {"source_format": "pdf", "layout_fidelity": "visual_reference"},
    }
