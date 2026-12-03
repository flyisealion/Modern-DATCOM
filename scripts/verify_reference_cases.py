"""Compare all 22 original decks against distributed and historical evidence."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from modern_datcom.native_backend import NativeEngine, NativeRunRequest, run_native
from modern_datcom.validation.parser import parse_output, semantic_digest
from modern_datcom.validation.compare import compare_outputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "build" / "reference-cases")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    engine = NativeEngine.bundled(ROOT)
    prior = json.loads((ROOT / "tests" / "gfortran-16.2-baseline.json").read_text("utf8"))
    rows = []
    for case, baseline in prior["cases"].items():
        deck = (ROOT / "references" / "validation" / case).with_suffix(".inp")
        run = run_native(NativeRunRequest(deck.read_bytes(), engine, input_name=deck.name),
                         args.output / "runs")
        row = dict(case=case, status=run.status)
        if run.output is not None:
            raw = parse_output(run.archive / "datcom.out")
            checks = compare_outputs(raw, parse_output(deck.with_suffix(".out")))
            row.update(distributed_matches=checks.passed, numeric_fields=len(checks.numeric),
                       numeric_differences=sum(not field["passed"] for field in checks.numeric),
                       structural_differences=len(checks.structural),
                       matches_historical=semantic_digest(raw) == baseline["semantic_sha256"])
        rows.append(row)
    (args.output / "summary.json").write_text(json.dumps(rows, indent=2) + "\n", encoding="utf8")
    print(json.dumps(rows, indent=2))
    return int(any(not row.get("matches_historical") for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())

