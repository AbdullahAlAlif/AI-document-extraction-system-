"""Run local invoice extraction: python batch.py [input-folder]."""
import json
import sys
from pathlib import Path

from pipeline import process_file

BASE = Path(__file__).resolve().parent


def main() -> int:
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else BASE / "documents"
    if not folder.is_dir():
        print(f"Input folder not found: {folder}")
        return 1
    results = []
    for path in sorted(p for p in folder.iterdir() if p.is_file()):
        try:
            result = process_file(path)
            results.append({"file": path.name, "status": "success", "result": result.model_dump(mode="json")})
        except ValueError as exc:
            results.append({"file": path.name, "status": "failed", "error": str(exc)})
    out = BASE / "output"
    out.mkdir(exist_ok=True)
    (out / "invoice_batch.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"Wrote {len(results)} entries to {out / 'invoice_batch.json'}")
    return int(any(e["status"] == "failed" for e in results))


if __name__ == "__main__":
    sys.exit(main())
