"""
Phase 5 - unverifiable claim leakage (Section 1.5.4, threat 3).

The verifier can wrongly accept a claim. This measures how often, by human audit:

  1. export   draw a random sample of claims the system marked supported
  2. label    a team member opens each claim's evidence and fills in
              human_label = correct | incorrect  (and notes)
  3. score    false-acceptance rate with a 95% Wilson interval

    python -m src.phase5.audit export --n 60
    python -m src.phase5.audit score

Files: experiments/phase5/audit/audit_sample.csv (fill this in), audit_result.json
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random

from .run import OUT_DIR
from .verify import SUPPORTED

AUDIT_DIR = OUT_DIR / "audit"
SAMPLE = AUDIT_DIR / "audit_sample.csv"
FIELDS = ["candidate_id", "claim_id", "type", "claim", "reason", "pmid", "quote",
          "graph_detail", "human_label", "notes"]


def export(n: int, seed: int) -> None:
    records = json.loads((OUT_DIR / "athar_phase5.json").read_text(encoding="utf-8"))
    accepted = [(r, c) for r in records for c in r["claims"] if c["status"] == SUPPORTED]
    if not accepted:
        raise SystemExit("No supported claims yet. Run src.phase5.run first.")
    sample = random.Random(seed).sample(accepted, min(n, len(accepted)))
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    if SAMPLE.exists():
        raise SystemExit(f"{SAMPLE} already exists; move it before exporting a new sample.")
    with SAMPLE.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r, c in sample:
            lit = c.get("literature_check", {})
            w.writerow({
                "candidate_id": r["candidate_id"], "claim_id": c["id"], "type": c["type"],
                "claim": c["text"], "reason": c["reason"], "pmid": lit.get("pmid") or "",
                "quote": lit.get("quote") or "", "graph_detail": c["graph_check"]["detail"],
                "human_label": "", "notes": "",
            })
    print(f"Wrote {len(sample)} of {len(accepted)} supported claims to {SAMPLE}")


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4))


def score() -> dict:
    with SAMPLE.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    labelled = [r for r in rows if r["human_label"].strip().lower() in ("correct", "incorrect")]
    wrong = sum(r["human_label"].strip().lower() == "incorrect" for r in labelled)
    by_type = {}
    for r in labelled:
        t = by_type.setdefault(r["type"], {"labelled": 0, "incorrect": 0})
        t["labelled"] += 1
        t["incorrect"] += r["human_label"].strip().lower() == "incorrect"
    result = {
        "sampled": len(rows), "labelled": len(labelled), "wrongly_accepted": wrong,
        "false_acceptance_rate": round(wrong / len(labelled), 4) if labelled else None,
        "ci95": wilson(wrong, len(labelled)), "by_type": by_type,
    }
    (AUDIT_DIR / "audit_result.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps(result, indent=1))
    return result


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="ATHAR Phase 5 claim audit")
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("--n", type=int, default=60)
    e.add_argument("--seed", type=int, default=42)
    sub.add_parser("score")
    args = ap.parse_args(argv)
    export(args.n, args.seed) if args.cmd == "export" else score()


if __name__ == "__main__":
    main()
