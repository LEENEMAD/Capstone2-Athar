
import json
import re
from pathlib import Path

BASE = Path("experiments/losartan_obesity_test")

results = json.loads(
    (BASE / "evidence_matching_results.json")
    .read_text(encoding="utf-8")
)

DRUG_NAMES = {
    "losartan",
    "perindopril",
    "metformin",
}


def mentioned_drugs(text):
    """Find explicitly mentioned drug names."""
    return {
        drug
        for drug in DRUG_NAMES
        if re.search(
            rf"\b{re.escape(drug)}\b",
            text,
            flags=re.IGNORECASE,
        )
    }


for item in results:
    claim_drugs = mentioned_drugs(item["claim"])
    source_drugs = mentioned_drugs(item["source_quote"])

    print("\n" + "=" * 60)
    print("CLAIM:", item["claim_id"])
    print("Drugs in claim:", sorted(claim_drugs))
    print("Drugs in source:", sorted(source_drugs))

    missing = claim_drugs - source_drugs

    if missing:
        print("DRUG IDENTITY: NOT ESTABLISHED")
        print("Missing from source:", sorted(missing))
    else:
        print("DRUG IDENTITY: PRESENT IN SOURCE")

    print("Qwen drug_match:", item["judge"].get("drug_match"))

