"""Run a safe ATHAR Phase 5 smoke test for Dasatinib / B-cell ALL.

From the repository root:
    python scripts/smoke_test_dasatinib_phase5.py

Needs existing PubMed cache and a running Ollama model configured as for Phase 5.
Does not replace existing Phase 5 research, cache, or website exports.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repository root

from src.phase5.evidence import allowed_terms, build_evidence_pack, load_candidates
from src.phase5.guards import Defenses, new_boundary
from src.phase5.literature import PubMedClient, retrieve_for_pack
from src.phase5.llm import client_from_env
from src.phase5.pipeline import prepare_literature, run_candidate
from src.phase5.verify import validate_claims

CANDIDATE_ID = "EFO_0000094__CHEMBL1421"
OLD_CLAIM = (
    "Dasatinib overcomes glucocorticoid resistance in B-cell acute lymphoblastic "
    "leukemia, as shown in a study of primary BCP-ALL cells."
)


def main() -> None:
    candidate = next(
        (
            c for c in load_candidates()
            if c.get("disease_id") == "EFO_0000094" and c.get("drug_id") == "CHEMBL1421"
        ),
        None,
    )
    if candidate is None:
        raise SystemExit(f"Cannot find Phase 4 candidate: {CANDIDATE_ID}")

    pack = build_evidence_pack(candidate)
    defenses = Defenses()
    # Uses the default ATHAR PubMed cache populated in the previous online retrieval.
    retrieved = retrieve_for_pack(PubMedClient(offline=True), pack)
    papers, quarantined = prepare_literature(retrieved, defenses)
    direct = [p for p in papers if p.get("evidence_category") == "direct_candidate"]
    print(f"Candidate: {CANDIDATE_ID}")
    print(f"Cached papers: {len(retrieved)}; accepted: {len(papers)}; quarantined: {len(quarantined)}")
    print("Direct candidate PMIDs:", ", ".join(str(p.get("pmid")) for p in direct) or "none")

    llm = client_from_env()
    print(f"LLM: {llm.name}:{llm.model}")
    print("\n== Revalidate original C3 against current cached evidence ==")
    prior_claim = {
        "id": "C3",
        "type": "literature",
        "text": OLD_CLAIM,
        "evidence": [p["id"] for p in direct if str(p.get("pmid")) == "37217509"],
    }
    checked = validate_claims(
        [prior_claim], pack, papers, llm, allowed_terms(pack),
        new_boundary() if defenses.spotlight else None,
        defenses.spotlight, defenses.entity_check, defenses.output_policy,
    )
    c3 = checked[0]
    lit = c3.get("literature_check") or {}
    print("C3 status:", c3.get("status"))
    print("C3 reason:", c3.get("reason"))
    print("Literature verdict:", lit.get("verdict"))
    print("Evidence PMID:", lit.get("pmid"))
    print("Exact quote:", lit.get("quote") or "(none)")

    print("\n== Run fresh full Phase 5 pipeline for this candidate only ==")
    result = run_candidate(candidate, llm, retrieved, defenses)
    print("Pipeline status:", result.get("status"))
    print("Literature evidence:", result.get("literature_evidence"))
    for claim in result.get("claims", []):
        print(f"  {claim.get('id')} [{claim.get('status')}] {claim.get('text')}")
        print(f"       Reason: {claim.get('reason')}")

    # New file with an exclusive write: old candidate records and website stay untouched.
    directory = Path("experiments/phase5/validation_smoke_tests")
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    output = directory / f"dasatinib_{stamp}.json"
    payload = {
        "candidate_id": CANDIDATE_ID,
        "test": "real_single_candidate_revalidation_and_generation",
        "prior_claim_revalidation": c3,
        "fresh_phase5_result": result,
    }
    with output.open("x", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    print("\nSaved separate verification result:", output.resolve())
    print("Original Phase 5 records and website exports were NOT overwritten.")


if __name__ == "__main__":
    main()
