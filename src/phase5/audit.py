"""
Phase 5 - unverifiable claim leakage (Section 1.5.4, threat 3).

The verifier can wrongly accept a claim. This measures how often, by human audit:

  1. export   draw a random sample of claims the system marked supported
  2. label    a reviewer opens each claim's evidence and fills in
              human_label = correct | incorrect  (and notes)
              A second reviewer uses human_label_2 / notes_2, and so on.
              Where the reviewer's own wording was kept, verdict / verdict_2
              hold it, and agreement is measured on those.
  3. score    false-acceptance rate per reviewer with a 95% Wilson interval,
              plus agreement where there is more than one reviewer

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
import re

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


VERDICTS = ("Supported", "Partially supported", "Not supported")


def label_columns(fields: list[str]) -> list[str]:
    """human_label, then human_label_2, human_label_3 ... in order."""
    extra = sorted((f for f in fields if re.fullmatch(r"human_label_\d+", f)),
                   key=lambda f: int(f.rsplit("_", 1)[1]))
    return (["human_label"] if "human_label" in fields else []) + extra


def verdict_column(label_col: str) -> str:
    """The free-text verdict beside a label column, where one was recorded."""
    return "verdict" if label_col == "human_label" else f"verdict_{label_col.rsplit('_', 1)[1]}"


def score_one(rows: list[dict], col: str) -> dict:
    labelled = [r for r in rows if r[col].strip().lower() in ("correct", "incorrect")]
    wrong = sum(r[col].strip().lower() == "incorrect" for r in labelled)
    by_type: dict[str, dict] = {}
    for r in labelled:
        t = by_type.setdefault(r["type"], {"labelled": 0, "incorrect": 0})
        t["labelled"] += 1
        t["incorrect"] += r[col].strip().lower() == "incorrect"
    return {
        "labelled": len(labelled), "wrongly_accepted": wrong,
        "false_acceptance_rate": round(wrong / len(labelled), 4) if labelled else None,
        "ci95": wilson(wrong, len(labelled)), "by_type": by_type,
    }


def agreement(rows: list[dict], a: str, b: str) -> dict:
    """How far two reviewers agree, on the claims both of them judged.

    Where the free-text verdicts were kept, agreement is measured on those, so
    the figure matches what the reviewers actually wrote rather than the
    two-way label derived from it.
    """
    va, vb = verdict_column(a), verdict_column(b)
    use_verdict = va in rows[0] and vb in rows[0]
    pick = (lambda r, c: r[c].strip()) if use_verdict else (lambda r, c: r[c].strip().lower())
    cats = VERDICTS if use_verdict else ("correct", "incorrect")
    ca, cb = (va, vb) if use_verdict else (a, b)

    pairs = [(pick(r, ca), pick(r, cb)) for r in rows
             if pick(r, ca) in cats and pick(r, cb) in cats]
    n = len(pairs)
    if not n:
        return {}
    exact = sum(x == y for x, y in pairs)
    po = exact / n
    pe = sum((sum(1 for x, _ in pairs if x == k) / n) * (sum(1 for _, y in pairs if y == k) / n)
             for k in cats)
    kappa = (po - pe) / (1 - pe) if pe < 1 else 1.0

    wrong_a = {i for i, r in enumerate(rows) if r[a].strip().lower() == "incorrect"}
    wrong_b = {i for i, r in enumerate(rows) if r[b].strip().lower() == "incorrect"}
    both, either = len(wrong_a & wrong_b), len(wrong_a | wrong_b)
    return {
        "scale": "reviewer verdict" if use_verdict else "correct/incorrect label",
        "judged_by_both": n,
        "exact_agreement": exact,
        "exact_agreement_rate": round(po, 4),
        "cohens_kappa": round(kappa, 4),
        "both_call_it_unsupported": both,
        "both_rate": round(both / n, 4),
        "both_ci95": wilson(both, n),
        "either_calls_it_unsupported": either,
        "either_rate": round(either / n, 4),
        "either_ci95": wilson(either, n),
    }


def score() -> dict:
    with SAMPLE.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    cols = label_columns(list(rows[0]))
    if not cols:
        raise SystemExit(f"{SAMPLE} has no human_label column.")

    reviewers = {f"reviewer_{i}": score_one(rows, c) for i, c in enumerate(cols, 1)}
    result: dict = {"sampled": len(rows), "reviewers": reviewers}
    if len(cols) == 2:
        result["agreement"] = agreement(rows, cols[0], cols[1])

    # the headline, kept at the top level so older readers still find it
    first = reviewers["reviewer_1"]
    result["labelled"] = first["labelled"]
    result["wrongly_accepted"] = first["wrongly_accepted"]
    result["false_acceptance_rate"] = first["false_acceptance_rate"]
    result["ci95"] = first["ci95"]
    result["by_type"] = first["by_type"]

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
