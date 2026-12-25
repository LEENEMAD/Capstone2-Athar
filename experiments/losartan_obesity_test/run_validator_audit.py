
import json
from pathlib import Path

from src.phase5.evidence import build_evidence_pack
from experiments.losartan_obesity_test.experimental_validator import audit_claim

BASE = Path("experiments/losartan_obesity_test")

candidate = json.loads(
    (BASE / "input.json").read_text(encoding="utf-8")
)[0]

record = json.loads(
    (
        BASE / "phase5_results/candidates/"
        "EFO_0001073__CHEMBL191.json"
    ).read_text(encoding="utf-8")
)

pack = build_evidence_pack(candidate)

results = [audit_claim(claim, pack) for claim in record["claims"]]

for result in results:
    print("\n" + "=" * 60)
    print("Claim:", result["claim_id"])
    print("Original status:", result["original_status"])
    print("Experimental graph:", result["experimental_graph"])
    print("Flags:", result["flags"])
    print("Review required:", result["review_required"])

output = BASE / "validator_audit.json"
output.write_text(
    json.dumps(results, indent=2),
    encoding="utf-8",
)

print("\nSaved audit:", output)
