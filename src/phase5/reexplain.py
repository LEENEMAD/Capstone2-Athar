"""
Phase 5 - rebuild written explanations from the saved claim verdicts.

Records written before the supported-only policy put partially supported claims
into the explanation using their original wording, so a sentence the verifier
had downgraded still read as though it had passed. This recomposes every saved
explanation from the claims already stored in the record.

No model calls, no PubMed: it only re-reads the verdicts in the saved files.
Claim verdicts themselves are never changed here; to re-judge claims, run
src.phase5.run again.

    python -m src.phase5.reexplain            # report what would change
    python -m src.phase5.reexplain --apply    # rewrite the saved records
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .pipeline import explanation_from_claims
from .run import OUT_DIR
from .verify import PARTIAL, SUPPORTED

NOTE = ("Excluded {n} partially supported claim(s) from the written explanation; "
        "they remain in claim validation.")


def restate(record: dict) -> dict:
    """Return the fields that change for one record, empty when nothing does."""
    claims = record.get("claims") or []
    explanation = explanation_from_claims(claims)
    flagged = [c["id"] for c in claims if c.get("status") != SUPPORTED]
    excluded = sum(c.get("status") == PARTIAL for c in claims)
    notes = [n for n in (record.get("notes") or [])
             if "partially supported claim(s) from the written explanation" not in n]
    if excluded:
        notes.append(NOTE.format(n=excluded))
    changed = {}
    if explanation != record.get("explanation"):
        changed["explanation"] = explanation
    if flagged != (record.get("flagged_claims") or []):
        changed["flagged_claims"] = flagged
    if notes != (record.get("notes") or []):
        changed["notes"] = notes
    return changed


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true", help="write the changes (default: report only)")
    ap.add_argument("--dir", type=Path, default=OUT_DIR, help="Phase 5 output directory")
    args = ap.parse_args(argv)

    paths = sorted((args.dir / "candidates").glob("*.json"))
    if not paths:
        raise SystemExit(f"No candidate records under {args.dir / 'candidates'}.")

    records, touched, emptied, dropped = [], 0, 0, 0
    for path in paths:
        record = json.loads(path.read_text(encoding="utf-8"))
        before = record.get("explanation")
        changed = restate(record)
        if changed:
            touched += 1
            dropped += len(changed.get("flagged_claims", record.get("flagged_claims") or [])) \
                - len(record.get("flagged_claims") or [])
            record.update(changed)
            if before and not record["explanation"]:
                emptied += 1
            if args.apply:
                path.write_text(json.dumps(record, indent=1), encoding="utf-8")
        records.append(record)

    if args.apply:
        (args.dir / "athar_phase5.json").write_text(json.dumps(records, indent=1), encoding="utf-8")

    with_text = sum(1 for r in records if r.get("explanation"))
    print(json.dumps({
        "records": len(records),
        "records_changed": touched,
        "claims_removed_from_explanations": dropped,
        "explanations_now_empty": emptied,
        "records_with_an_explanation": with_text,
        "written": bool(args.apply),
    }, indent=1))
    if not args.apply:
        print("\nNothing was written. Re-run with --apply to save these changes.")


if __name__ == "__main__":
    main()
