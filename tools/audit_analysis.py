"""Measure the claim validator against the human audit.

    python tools/audit_analysis.py

Reads the labelled audit sample and the current Phase 5 output, and reports
how often the validator's decision matched the reviewer's judgement.
"""

import csv
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "experiments/phase5/audit/audit_sample_v1.csv"
RESULTS = ROOT / "experiments/phase5/athar_phase5.json"

SHOWN = {"supported"}   # the published explanation contains supported claims only

def pct(n, d):
    return f"{100 * n / d:.1f}%" if d else "n/a"


def main():
    rows = [r for r in csv.DictReader(SAMPLE.open(encoding="utf-8"))
            if r["human_label"]]
    records = {r["candidate_id"]: r for r in json.loads(RESULTS.read_text(encoding="utf-8"))}

    print(f"Audited claims: {len(rows)}")
    labels = Counter(r["human_label"] for r in rows)
    print(f"Reviewer: {labels['correct']} correct, {labels['incorrect']} incorrect")

    # --- 1. the validator as it was when the sample was drawn -------------
    # Every claim in this sample was accepted as 'supported' at that time.
    wrong = labels["incorrect"]
    print("\n== Validator v1 (all 60 claims were accepted) ==")
    print(f"Precision          : {pct(labels['correct'], len(rows))}")
    print(f"False acceptance   : {pct(wrong, len(rows))}")

    print("\nBy claim type:")
    by_type = Counter((r["type"], r["human_label"]) for r in rows)
    types = sorted({r["type"] for r in rows})
    print(f"{'type':<16}{'audited':>9}{'incorrect':>11}{'rate':>9}")
    for t in types:
        ok, bad = by_type[(t, "correct")], by_type[(t, "incorrect")]
        print(f"{t:<16}{ok + bad:>9}{bad:>11}{pct(bad, ok + bad):>9}")

    # --- 2. what the current validator says about the same claims ---------
    print("\n== Current validator, same 60 claims ==")
    grid = Counter()
    unmatched = 0
    for r in rows:
        rec = records.get(r["candidate_id"])
        match = [c for c in (rec.get("claims") or []) if c["text"].strip() == r["claim"].strip()] if rec else []
        if not match:
            unmatched += 1
            continue
        grid[(r["human_label"], match[0]["status"])] += 1

    if unmatched:
        print(f"({unmatched} claims could not be matched in the current output)")

    print(f"{'reviewer':<12}{'supported':>11}{'partial':>10}{'unsupported':>13}")
    for label in ("correct", "incorrect"):
        print(f"{label:<12}{grid[(label, 'supported')]:>11}"
              f"{grid[(label, 'partially_supported')]:>10}"
              f"{grid[(label, 'unsupported')]:>13}")

    shown_total = sum(v for (lab, st), v in grid.items() if st in SHOWN)
    shown_wrong = sum(v for (lab, st), v in grid.items() if st in SHOWN and lab == "incorrect")
    caught = sum(v for (lab, st), v in grid.items() if st not in SHOWN and lab == "incorrect")
    lost = sum(v for (lab, st), v in grid.items() if st not in SHOWN and lab == "correct")

    print(f"\nStill shown to the user : {shown_total}")
    print(f"  of those, incorrect   : {shown_wrong}  ({pct(shown_wrong, shown_total)})")
    print(f"Incorrect claims caught : {caught} of {labels['incorrect']}")
    print(f"Correct claims dropped  : {lost} of {labels['correct']}")


if __name__ == "__main__":
    main()