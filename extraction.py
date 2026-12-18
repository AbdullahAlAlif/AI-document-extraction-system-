"""Read documents page by page. OCR dependencies are loaded only when needed."""
import io
import os
import re
from pathlib import Path
from typing import Iterator

import pymupdf
from PIL import Image, ImageOps

from schemas import SourcePart

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}
DOCUMENT_EXT = IMAGE_EXT | {".pdf", ".xlsx", ".xls", ".csv"}


def _ocr_once(image: Image.Image) -> tuple[str, float]:
    import pytesseract

    executable = os.getenv("TESSERACT_CMD")
    if executable:
        pytesseract.pytesseract.tesseract_cmd = executable
    data = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT, timeout=90)
    words, scores = [], []
    for text, confidence in zip(data["text"], data["conf"]):
        if text.strip():
            words.append(text)
            if float(confidence) >= 0:
                scores.append(float(confidence))
    # Preserve line breaks using Tesseract's block/paragraph/line identifiers.
    lines, previous = [], None
    for i, text in enumerate(data["text"]):
        if not text.strip():
            continue
        key = tuple(data[k][i] for k in ("block_num", "par_num", "line_num"))
        if key != previous:
            lines.append([])
            previous = key
        lines[-1].append(text)
    return "\n".join(" ".join(line) for line in lines), sum(scores) / len(scores) if scores else 0


def ocr_image(image: Image.Image, tools: set[str]) -> str:
    image = ImageOps.exif_transpose(image).convert("RGB")
    tools.add("tesseract")
    text, confidence = _ocr_once(image)
    if confidence < 65 or len(re.findall(r"\w+", text)) < 5:
        # Retry with contrast and upscaling for small or faint scans.
        gray = ImageOps.autocontrast(ImageOps.grayscale(image))
        if gray.width < 1600:
            scale = min(2, 1600 / max(gray.width, 1))
            gray = gray.resize((round(gray.width * scale), round(gray.height * scale)))
        retry, score = _ocr_once(gray)
        if score > confidence or (not text.strip() and retry.strip()):
            text = retry
    return text


def iter_text(path: Path, tools: set[str]) -> Iterator[SourcePart]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        tools.add("pymupdf")
        with pymupdf.open(stream=path.read_bytes(), filetype="pdf") as doc:
            if doc.needs_pass:
                raise ValueError("Password-protected PDF")
            for index, page in enumerate(doc, 1):
                text = page.get_text("text", sort=True).strip()
                # A scanned page may contain only a page number or a small text overlay.
                if len(re.sub(r"\s", "", text)) < 30 and page.get_images():
                    pix = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
                    with Image.open(io.BytesIO(pix.tobytes("png"))) as image:
                        text = ocr_image(image, tools)
                yield SourcePart(text=text, page=index)
    elif suffix in IMAGE_EXT:
        with Image.open(path) as image:
            for index in range(getattr(image, "n_frames", 1)):
                image.seek(index)
                yield SourcePart(text=ocr_image(image.copy(), tools), page=index + 1)
    else:
        raise ValueError(f"Unsupported file type: {suffix}")
