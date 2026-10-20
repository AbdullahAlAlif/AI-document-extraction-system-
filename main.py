import io
import logging
from functools import lru_cache
from pathlib import Path

import fitz  # PyMuPDF
import numpy as np
import pytesseract
from docx import Document
from PIL import Image, UnidentifiedImageError

IN_DIR, OUT_DIR = Path("/documents"), Path("output")
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
HANDWRITING_CONF = 60  # mean Tesseract confidence below this => handwritten
MIN_IMG_SIZE = 100     # skip tiny embedded images (icons, bullets)

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("extract")


@lru_cache(maxsize=1)
def paddle():
    from paddleocr import PaddleOCR  # lazy: heavy import, only needed for handwriting
    return PaddleOCR(lang="en")


def is_handwritten(img: Image.Image) -> bool:
    data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
    confs = [float(c) for c, t in zip(data["conf"], data["text"]) if t.strip() and float(c) >= 0]
    return not confs or sum(confs) / len(confs) < HANDWRITING_CONF


def paddle_text(img: Image.Image) -> str:
    lines = []
    for page in paddle().ocr(np.array(img)) or []:
        if isinstance(page, dict):                      # PaddleOCR 3.x
            lines += page.get("rec_texts", [])
        else:                                           # PaddleOCR 2.x
            lines += [item[1][0] for item in page or []]
    return "\n".join(lines)


def ocr(img: Image.Image) -> str:
    img = img.convert("RGB")
    return paddle_text(img) if is_handwritten(img) else pytesseract.image_to_string(img)


def from_image(path: Path) -> str:
    with Image.open(path) as img:
        return ocr(img)


def embedded_ocr(blobs) -> str:
    texts = []
    for blob in blobs:
        try:
            img = Image.open(io.BytesIO(blob))
            if min(img.size) >= MIN_IMG_SIZE:
                texts.append(ocr(img).strip())
        except (UnidentifiedImageError, OSError) as e:
            log.warning("  skipped embedded image: %s", e)
    return "\n".join(t for t in texts if t)


def from_pdf(path: Path) -> str:
    with fitz.open(path) as doc:
        if doc.needs_pass:
            raise ValueError("password-protected PDF")
        parts = []
        for page in doc:
            parts.append(page.get_text())
            blobs = [doc.extract_image(x[0])["image"] for x in page.get_images(full=True)]
            parts.append(embedded_ocr(blobs))
    return "\n".join(p for p in parts if p.strip())


def from_docx(path: Path) -> str:
    doc = Document(path)
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        parts += [c.text for row in table.rows for c in row.cells]
    blobs = [r.target_part.blob for r in doc.part.rels.values() if "image" in r.reltype]
    parts.append(embedded_ocr(blobs))
    return "\n".join(p for p in parts if p.strip())


HANDLERS = {".pdf": from_pdf, ".docx": from_docx, **{e: from_image for e in IMAGE_EXT}}


def main():
    OUT_DIR.mkdir(exist_ok=True)
    for path in sorted(p for p in IN_DIR.iterdir() if p.is_file()):
        handler = HANDLERS.get(path.suffix.lower())
        if not handler:
            log.warning("unsupported, skipped: %s", path.name)
            continue
        try:
            text = handler(path)
            (OUT_DIR / f"{path.stem}.txt").write_text(text, encoding="utf-8")
            log.info("ok: %s (%d chars)", path.name, len(text))
        except Exception as e:  # corrupted, encrypted, unreadable, etc.
            log.error("failed: %s -> %s", path.name, e)


if __name__ == "__main__":
    main()