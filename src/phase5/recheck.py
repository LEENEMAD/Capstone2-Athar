"""
Phase 5 - re-apply the deterministic audit checks to records already saved.

The four checks added after the first claim audit (verify.weak_gene_disease,
quote_addresses_claim, combination_evidence, numbers_in_source) only ever ran
as an offline replay. Records saved before them still carry the verdicts of the
verifier as it was. This re-applies the checks to the saved claims and rewrites
the verdicts they change.

No model calls: the original judge verdict, PMID and quotation are read from the
saved record. Only the deterministic checks run again, so a claim can be
downgraded here but never promoted. This is not a fresh evaluation of the
pipeline; to re-judge claims against the model, run src.phase5.run instead.

numbers_in_source and part of combination_evidence need the paper abstract,
which lives in the PubMed cache (experiments/phase5/cache/, kept out of git).
Where the abstract is missing the check is skipped and counted as unchecked,
never as a pass.

    python -m src.phase5.recheck            # report what would change
    python -m src.phase5.recheck --apply    # rewrite the saved records
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from .confidence import confidence
from .evidence import PHASE4_JSON, build_evidence_pack, candidate_key
from .literature import CACHE_DIR
from .pipeline import explanation_from_claims, literature_evidence
from .run import OUT_DIR
from .verify import (PARTIAL, SUPPORTED, UNSUPPORTED, combination_evidence,
                     numbers_in_source, quote_addresses_claim, weak_gene_disease)


def load_packs(path: Path = PHASE4_JSON) -> dict:
    """candidate_id -> evidence pack, for the graph facts behind each claim."""
    return {candidate_key(c): build_evidence_pack(c)
            for c in json.loads(path.read_text(encoding="utf-8"))}


def abstract_for(pmid: str, cache_dir: Path = CACHE_DIR) -> str | None:
    """The cached abstract for a PMID, or None when it was never cached here."""
    path = cache_dir / "papers" / f"{pmid}.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("abstract") or ""
    except (ValueError, OSError):
        return None


def recheck_claim(claim: dict, pack: dict, papers: dict, drug: str,
                  counts: Counter, cache_dir: Path = CACHE_DIR) -> bool:
    """Apply the deterministic checks to one supported claim. True when changed."""
    if claim.get("status") != SUPPORTED:
        return False

    # 1. A gene-disease edge carried by too few records is partial support only.
    if claim.get("type") == "gene_disease":
        genes = {g["id"]: g for g in pack.get("genes", [])}
        for gene in (genes.get(e) for e in claim.get("evidence") or []):
            if gene is None:
                continue
            thin = weak_gene_disease(gene)
            if thin:
                claim["status"] = PARTIAL
                claim["reason"] = f"{claim.get('reason', '')}; downgraded on recheck: {thin}"[:300]
                claim.setdefault("recheck", {})["weak_gene_disease"] = thin
                counts["downgraded: thin graph link"] += 1
                return True

    check = claim.get("literature_check") or {}
    quote = check.get("quote") or ""
    if not quote:
        return False
    paper = papers.get(str(check.get("pmid") or ""))

    # 2. A quote that names neither side of the claim is not evidence for it.
    if not quote_addresses_claim(claim, quote):
        claim["status"] = UNSUPPORTED
        claim["reason"] = f"{claim.get('reason', '')}; discarded on recheck: quote names neither subject nor object"[:300]
        claim.setdefault("recheck", {})["off_target_quote"] = quote[:300]
        counts["discarded: off-target quote"] += 1
        return True

    if paper is None:
        counts["unchecked: cited paper not in the record"] += 1
        return False

    # The saved record keeps titles but not abstracts; fill them from the cache.
    abstract = paper.get("abstract")
    if abstract is None:
        abstract = abstract_for(str(paper.get("pmid") or ""), cache_dir)
    if abstract is None:
        counts["unchecked: abstract not cached (checks 3 and 4)"] += 1
        return False
    paper = {**paper, "abstract": abstract}

    # 3. A figure in the claim must appear in the cited abstract.
    missing = numbers_in_source(claim.get("text", ""), paper)
    if missing:
        claim["status"] = PARTIAL
        claim["reason"] = f"{claim.get('reason', '')}; downgraded on recheck: {missing}"[:300]
        claim.setdefault("recheck", {})["numbers_in_source"] = missing
        counts["downgraded: figure absent from the abstract"] += 1
        return True

    # 4. A combination result is not evidence for this drug on its own.
    combination = combination_evidence(quote, paper, drug)
    if combination:
        claim["status"] = PARTIAL
        claim["reason"] = f"{claim.get('reason', '')}; downgraded on recheck: {combination}"[:300]
        claim.setdefault("recheck", {})["combination_evidence"] = combination
        counts["downgraded: combination credited to one drug"] += 1
        return True
    return False


def recheck_record(record: dict, pack: dict, counts: Counter,
                   cache_dir: Path = CACHE_DIR) -> bool:
    papers = {str(p.get("pmid")): p for p in record.get("literature") or []}
    claims = record.get("claims") or []
    changed = [recheck_claim(c, pack, papers, record.get("drug_name", ""), counts, cache_dir)
               for c in claims]
    if not any(changed):
        return False
    record["explanation"] = explanation_from_claims(claims)
    record["flagged_claims"] = [c["id"] for c in claims if c.get("status") != SUPPORTED]
    record["confidence"] = confidence(pack, claims)
    record["literature_evidence"] = literature_evidence(claims)
    return True


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true", help="write the changes (default: report only)")
    ap.add_argument("--dir", type=Path, default=OUT_DIR, help="Phase 5 output directory")
    ap.add_argument("--cache", type=Path, default=CACHE_DIR, help="PubMed cache directory")
    args = ap.parse_args(argv)

    paths = sorted((args.dir / "candidates").glob("*.json"))
    if not paths:
        raise SystemExit(f"No candidate records under {args.dir / 'candidates'}.")
    packs = load_packs()

    counts: Counter = Counter()
    records, touched = [], 0
    for path in paths:
        record = json.loads(path.read_text(encoding="utf-8"))
        pack = packs.get(record["candidate_id"])
        if pack is None:
            counts["skipped: no Phase 4 candidate"] += 1
            records.append(record)
            continue
        if recheck_record(record, pack, counts, args.cache):
            touched += 1
            if args.apply:
                path.write_text(json.dumps(record, indent=1), encoding="utf-8")
        records.append(record)

    if args.apply:
        (args.dir / "athar_phase5.json").write_text(json.dumps(records, indent=1), encoding="utf-8")

    status = Counter(c["status"] for r in records for c in (r.get("claims") or []))
    print(json.dumps({
        "records": len(records),
        "records_changed": touched,
        "by_check": dict(counts),
        "claim_status_after": dict(status),
        "records_with_an_explanation": sum(1 for r in records if r.get("explanation")),
        "written": bool(args.apply),
    }, indent=1))
    if not args.apply:
        print("\nNothing was written. Re-run with --apply to save these changes.")


if __name__ == "__main__":
    main()
