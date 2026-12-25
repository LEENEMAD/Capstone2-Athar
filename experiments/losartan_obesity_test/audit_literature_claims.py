
import json
import re
from pathlib import Path

RESULT = Path(
    "experiments/losartan_obesity_test/"
    "phase5_results/candidates/"
    "EFO_0001073__CHEMBL191.json"
)

data = json.loads(RESULT.read_text(encoding="utf-8"))

drug = "losartan"


def mentions_drug(text, name):
    return bool(
        re.search(
            rf"\b{re.escape(name)}\b",
            text or "",
            flags=re.IGNORECASE,
        )
    )


for claim in data["claims"]:
    if claim["id"] not in ("C2", "C4"):
        continue

    check = claim["literature_check"]
    quote = check.get("quote") or ""

    print("\n" + "=" * 65)
    print("CLAIM:", claim["id"])
    print("TEXT:", claim["text"])
    print("ORIGINAL STATUS:", claim["status"])
    print("CITED PMID:", check.get("pmid"))
    print("QUOTE:", quote)

    has_drug = mentions_drug(quote, drug)

    print("\nDRUG IDENTITY CHECK:")
    print("Losartan mentioned in quote:", has_drug)

    if not has_drug:
        print("AUDIT RESULT: INSUFFICIENT DRUG-SPECIFIC SUPPORT")
        print(
            "The quotation does not establish evidence "
            "for Losartan. Further context is required."
        )
    else:
        print("AUDIT RESULT: REQUIRES SEMANTIC REVIEW")
        print(
            "Drug name is present, but the claimed "
            "relationship must still be verified."
        )

print("\nAudit complete. Original results were not modified.")
