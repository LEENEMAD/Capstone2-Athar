
import json
from pathlib import Path

from src.phase5.evidence import build_evidence_pack, allowed_terms
from src.phase5.guards import unknown_entities

BASE = Path("experiments/losartan_obesity_test")

candidate = json.loads(
    (BASE / "input.json").read_text(encoding="utf-8")
)[0]

record = json.loads(
    (
        BASE / "recent_study_phase5_results"
        / "EFO_0001073__CHEMBL191.json"
    ).read_text(encoding="utf-8")
)

pack = build_evidence_pack(candidate)

# Original graph-based allowlist
graph_allowed = allowed_terms(pack)

# Load papers actually supplied to the experiment
papers = {}
for ref in record["literature"]:
    pmid = str(ref["pmid"])
    path = BASE / "expanded_search_cache/papers" / f"{pmid}.json"

    if not path.exists():
        path = BASE / "phase5_results/cache/papers" / f"{pmid}.json"

    paper = json.loads(path.read_text(encoding="utf-8"))
    papers[ref["id"]] = paper


def source_aware_check(claim):
    text = claim["text"]
    original_unknown = unknown_entities(text, graph_allowed)

    # No unknown entities: normal graph check can proceed.
    if not original_unknown:
        return "pass", []

    cited_papers = [
        papers[ref]
        for ref in claim.get("evidence", [])
        if ref in papers
    ]

    if not cited_papers:
        return "reject", original_unknown

    still_unknown = []

    for entity in original_unknown:
        found = any(
            entity.lower() in (
                p["title"] + " " + p["abstract"]
            ).lower()
            for p in cited_papers
        )

        if not found:
            still_unknown.append(entity)

    if still_unknown:
        return "reject", still_unknown

    return "requires_literature_verification", original_unknown


for claim in record["claims"]:
    result, entities = source_aware_check(claim)

    print("\n" + "=" * 60)
    print("CLAIM:", claim["id"])
    print("TEXT:", claim["text"])
    print("ORIGINAL:", claim["status"])
    print("SOURCE-AWARE RESULT:", result)
    print("ENTITIES:", entities)
