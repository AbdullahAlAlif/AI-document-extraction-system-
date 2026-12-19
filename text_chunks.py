import json


def chunks(extracted_text: str | None, invoices: list[dict], size=1200, overlap=150, filename=None):
    """Keep PDF page references. Add current structured results for corrected fields."""
    import re
    if size <= overlap or overlap < 0:
        raise ValueError("Chunk size must exceed non-negative overlap")
    sections = re.split(r"(?m)^--- Page (\d+) ---[ \t]*\n?", extracted_text or "")
    sources = [(None, "filename", filename)] if filename else []
    if sections[0].strip():
        sources.append((None, "text", sections[0]))
    for i in range(1, len(sections), 2):
        sources.append((int(sections[i]), "text", sections[i + 1]))
    sources.extend((None, "invoice", json.dumps(data, ensure_ascii=False)) for data in invoices)
    for page, kind, text in sources:
        text = text.replace("\x00", "").strip()
        start = 0
        while start < len(text):
            end = min(start + size, len(text))
            yield {"page": page, "kind": kind, "text": text[start:end]}
            if end == len(text):
                break
            start = end - overlap
