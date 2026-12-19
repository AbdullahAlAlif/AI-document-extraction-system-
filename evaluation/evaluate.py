"""Measure local extraction against synthetic labels. Requires requirements-dev.txt."""
import argparse
import json
import os
import platform
import sys
import tempfile
import time
from contextlib import ExitStack
from decimal import Decimal, InvalidOperation
from importlib.metadata import version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from generate_dataset import generate

FIELDS = ("invoice_number", "invoice_date", "supplier_name", "customer_name",
          "currency", "subtotal", "tax", "total", "line_items")
MONEY = {"subtotal", "tax", "total", "quantity", "unit_price", "amount"}


def normalized(value, key):
    if value is None:
        return None
    if key in MONEY:
        try:
            return Decimal(str(value))
        except InvalidOperation:
            return str(value)
    if key == "line_items":
        return sorted((tuple((k, normalized(v, k)) for k, v in sorted(item.items()))
                       for item in value), key=repr)
    return " ".join(str(value).casefold().split())


def evaluate(folder, labels):
    from pipeline import process_file

    rows = []
    for case in labels:
        start = time.perf_counter()
        actual, error, success = None, None, False
        try:
            result = process_file(folder / case["filename"])
            success = bool(result.invoices)
            if len(result.invoices) == 1:
                actual = result.invoices[0].data.model_dump(mode="json")
            elif success:
                error = "Expected exactly one invoice"
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
        elapsed = time.perf_counter() - start
        expected = case["expected"]
        correct = [] if expected is None else [
            key for key in FIELDS if actual is not None and
            normalized(actual.get(key), key) == normalized(expected.get(key), key)]
        rows.append({"file": case["filename"], "kind": case["kind"], "valid": expected is not None,
                     "success": success, "seconds": round(elapsed, 4), "correct_fields": correct,
                     "error": error})
    return rows


def report(rows):
    valid = [r for r in rows if r["valid"]]
    correct = sum(len(r["correct_fields"]) for r in valid)
    total_fields = len(valid) * len(FIELDS)
    successes = sum(r["success"] for r in rows)
    valid_success = sum(r["success"] for r in valid)
    seconds = sum(r["seconds"] for r in rows)
    lines = ["# Extraction evaluation", "",
             "Synthetic, generated fixtures. Local rules and OCR only. Gemini is disabled.",
             "A successful document returns at least one invoice. Corrupt inputs are included in the overall failure rate.",
             "Field accuracy uses nine fields per valid document, with failed documents counting as zero correct. "
             "Line items are compared as a complete normalized list. Monetary values use Decimal equality.", "",
             f"- Python {platform.python_version()} on {platform.system()} {platform.machine()}",
             f"- PyMuPDF {version('pymupdf')}, Tesseract executable availability depends on the host",
             f"- Field accuracy {correct}/{total_fields} ({100 * correct / total_fields:.1f}%)",
             f"- Valid document success {valid_success}/{len(valid)} ({100 * valid_success / len(valid):.1f}%)",
             f"- Overall document success {successes}/{len(rows)} ({100 * successes / len(rows):.1f}%)",
             f"- Overall failure rate {len(rows) - successes}/{len(rows)} ({100 * (len(rows) - successes) / len(rows):.1f}%)",
             f"- Total processing time {seconds:.3f} s; mean {seconds / len(rows):.3f} s per document", "",
             "| File | Type | Result | Correct fields | Seconds |",
             "| --- | --- | --- | --- | ---: |"]
    for row in rows:
        result = "Success" if row["success"] else "Failed"
        if not row["valid"]:
            result += " (expected failure)" if not row["success"] else " (unexpected)"
        fields = f"{len(row['correct_fields'])}/{len(FIELDS)}" if row["valid"] else "—"
        lines.append(f"| {row['file']} | {row['kind']} | {result} | {fields} | {row['seconds']:.4f} |")
    errors = [r for r in rows if r["error"]]
    if errors:
        lines += ["", "## Errors", ""]
        lines += [f"- {r['file']} · {r['error']}" for r in errors]
    lines += ["", "These results describe this small synthetic dataset and the host used for this run. "
              "They do not establish accuracy on real invoices or production throughput."]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path(__file__).with_name("report.md"))
    parser.add_argument("--keep-dir", type=Path, help="Keep generated input files in this directory")
    args = parser.parse_args()
    os.environ["ENABLE_GEMINI"] = "0"
    with ExitStack() as stack:
        folder = args.keep_dir or Path(stack.enter_context(tempfile.TemporaryDirectory()))
        labels = generate(folder)
        rows = evaluate(folder, labels)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(report(rows), encoding="utf-8")
    args.output.with_suffix(".json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    print(f"Evaluation written to {args.output}")


if __name__ == "__main__":
    main()
