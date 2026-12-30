"""Compare repeated Phase 5 runs on the same candidate.

    python tools/reproducibility_check.py experiments/repro/run1 experiments/repro/run2 ...

Language models are probabilistic, so the same input can produce different
output. This reports how far three runs of one candidate agree.
"""

import json
import sys
from pathlib import Path


def load(run_dir):
    path = Path(run_dir) / "athar_phase5.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    if not records:
        raise SystemExit(f"{path} holds no records")
    return records[0]


def compare_literature(dirs, runs):
    """Did each run retrieve the same papers? Different evidence in, different claims out."""
    pmids = [{p["pmid"] for p in (r.get("literature") or [])} for r in runs]
    shared = set.intersection(*pmids)
    union = set.union(*pmids)
    print("\n-- retrieved literature --")
    for name, s in zip(dirs, pmids):
        print(f"{Path(name).name:<8}{len(s):>4} papers")
    print(f"PMIDs in every run : {len(shared)} of {len(union)} distinct")
    if union:
        print(f"Retrieval agreement: {len(shared) / len(union):.2f}")
    print("Same papers in all runs:", "yes" if len(shared) == len(union) else "no")


def main():
    dirs = sys.argv[1:]
    if len(dirs) < 2:
        raise SystemExit("give at least two run directories")

    runs = [load(d) for d in dirs]
    print(f"Candidate: {runs[0]['candidate_id']}  ({runs[0].get('drug_name')})")
    print(f"Runs compared: {len(runs)}\n")

    print(f"{'run':<8}{'claims':>8}{'supported':>11}{'partial':>9}{'unsup':>7}{'confidence':>12}")
    for name, r in zip(dirs, runs):
        claims = r.get("claims") or []
        c = lambda s: sum(1 for x in claims if x["status"] == s)
        level = (r.get("confidence") or {}).get("level")
        print(f"{Path(name).name:<8}{len(claims):>8}{c('supported'):>11}"
              f"{c('partially_supported'):>9}{c('unsupported'):>7}{str(level):>12}")

    texts = [{x["text"].strip() for x in (r.get("claims") or [])} for r in runs]
    shared = set.intersection(*texts)
    union = set.union(*texts)
    print(f"\nClaim texts identical in every run : {len(shared)} of {len(union)} distinct")
    print(f"Jaccard agreement                  : {len(shared) / len(union):.2f}" if union else "")

    explanations = {(r.get("explanation") or "").strip() for r in runs}
    print(f"Explanation text identical         : {'yes' if len(explanations) == 1 else 'no'}")

    levels = {(r.get("confidence") or {}).get("level") for r in runs}
    print(f"Confidence level identical         : {'yes' if len(levels) == 1 else 'no'}")

    only = [t - shared for t in texts]
    if any(only):
        print("\nClaims that appeared in some runs but not all:")
        for name, s in zip(dirs, only):
            for t in sorted(s):
                print(f"  [{Path(name).name}] {t[:100]}")

    compare_literature(dirs, runs)


if __name__ == "__main__":
    main()