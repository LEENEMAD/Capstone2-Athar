"""
Phase 5 - command line runner.

    python -m src.phase5.run --disease EFO_0000514 --limit 3     # pilot
    python -m src.phase5.run --all                                # all 1,000 candidates
    python -m src.phase5.run --all --offline                      # re-run from cached literature

Outputs (experiments/phase5/):
  candidates/<disease>__<drug>.json   one record per candidate (resumable: existing
                                      records are skipped unless --overwrite)
  athar_phase5.json                   all records, read by ATHAR-web
  run_manifest.json                   model, prompt version, defenses, counts
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from .evidence import PHASE4_JSON, ROOT, build_evidence_pack, candidate_key, load_candidates
from .guards import Defenses
from .literature import OfflineCacheMiss, PubMedClient, retrieve_for_pack
from .llm import client_from_env
from .pipeline import run_candidate
from .prompts import prompt_version

OUT_DIR = ROOT / "experiments/phase5"


def select(candidates: list[dict], args) -> list[dict]:
    chosen = candidates
    if args.disease:
        chosen = [c for c in chosen if c["disease_id"] == args.disease
                  or c["disease_name"].lower() == args.disease.lower()]
        if not chosen:
            sys.exit(f"No Phase 4 candidates for disease '{args.disease}'.")
        chosen = sorted(chosen, key=lambda c: c["prediction_rank"])[: args.limit]
    elif not args.all:
        sys.exit("Choose --disease <id or name> [--limit N] or --all.")
    return chosen


def write_combined(out_dir: Path) -> list[dict]:
    records = []
    for path in sorted((out_dir / "candidates").glob("*.json")):
        records.append(json.loads(path.read_text(encoding="utf-8")))
    (out_dir / "athar_phase5.json").write_text(json.dumps(records, indent=1), encoding="utf-8")
    return records


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="ATHAR Phase 5: explanations and claim validation")
    ap.add_argument("--disease", help="EFO/MONDO id or exact disease name")
    ap.add_argument("--limit", type=int, default=10, help="top-N candidates for --disease")
    ap.add_argument("--all", action="store_true", help="run every Phase 4 candidate")
    ap.add_argument("--offline", action="store_true", help="use cached PubMed results only")
    ap.add_argument("--overwrite", action="store_true", help="redo candidates that already have output")
    ap.add_argument("--no-defenses", action="store_true", help="disable prompt-injection defenses (experiments only)")
    ap.add_argument("--input", default=str(PHASE4_JSON))
    ap.add_argument("--out", default=str(OUT_DIR))
    args = ap.parse_args(argv)

    out_dir = Path(args.out)
    (out_dir / "candidates").mkdir(parents=True, exist_ok=True)
    defenses = Defenses.all_off() if args.no_defenses else Defenses()
    llm = client_from_env()
    pubmed = PubMedClient(cache_dir=out_dir / "cache", offline=args.offline)

    chosen = select(load_candidates(Path(args.input)), args)
    print(f"ATHAR Phase 5 | model {llm.name}:{llm.model} | prompts {prompt_version()} | {len(chosen)} candidates")
    for i, cand in enumerate(chosen, 1):
        target = out_dir / "candidates" / f"{candidate_key(cand)}.json"
        if target.exists() and not args.overwrite:
            continue
        pack = build_evidence_pack(cand)
        try:
            papers = retrieve_for_pack(pubmed, pack)
        except OfflineCacheMiss:
            print(f"[{i}/{len(chosen)}] {candidate_key(cand)}: not in literature cache, skipped (run once online)")
            continue
        record = run_candidate(cand, llm, papers, defenses)
        target.write_text(json.dumps(record, indent=1), encoding="utf-8")
        counts = Counter(c["status"] for c in record["claims"])
        level = record["confidence"]["level"] if record["confidence"] else "-"
        print(f"[{i}/{len(chosen)}] {pack['drug']['base_name']} -> {pack['disease']['name']}: "
              f"{record['status']}, {len(record['literature'])} papers, claims {dict(counts)}, "
              f"confidence {level}, literature {record.get('literature_evidence')}")

    records = write_combined(out_dir)
    all_claims = [c for r in records for c in r["claims"]]
    manifest = {
        "model": f"{llm.name}:{llm.model}", "prompt_version": prompt_version(),
        "defenses": defenses.as_dict(), "input": str(Path(args.input).relative_to(ROOT)) if Path(args.input).is_relative_to(ROOT) else args.input,
        "candidates": len(records),
        "status": dict(Counter(r["status"] for r in records)),
        "claims": dict(Counter(c["status"] for c in all_claims)),
        "confidence": dict(Counter(r["confidence"]["level"] for r in records if r["confidence"])),
        "literature_evidence": dict(Counter(r.get("literature_evidence", "none_found") for r in records)),
        "quarantined_papers": sum(len(r["quarantined_literature"]) for r in records),
    }
    (out_dir / "run_manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(json.dumps(manifest, indent=1))


if __name__ == "__main__":
    main()
