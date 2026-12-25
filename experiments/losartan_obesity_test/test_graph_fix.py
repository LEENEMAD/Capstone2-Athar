
import json

from src.phase5.evidence import build_evidence_pack
from src.phase5.verify import graph_check

INPUT = "experiments/losartan_obesity_test/input.json"

with open(INPUT, encoding="utf-8") as f:
    candidate = json.load(f)[0]

pack = build_evidence_pack(candidate)


def safer_graph_check(claim, pack):
    original = graph_check(claim, pack)

    if claim.get("type") != "drug_gene":
        return original

    cited = set(claim.get("evidence") or [])
    genes = [g for g in pack["genes"] if g["id"] in cited]

    if not genes:
        return original

    gene = genes[0]
    text = claim.get("text", "").lower()

    if gene["drug_relation"] == "TRANSPORTER":
        unsupported_mechanisms = (
            "gene expression",
            "upregulat",
            "downregulat",
            "receptor mechanism",
            "transcription",
        )

        if any(term in text for term in unsupported_mechanisms):
            return {
                "result": "partial",
                "detail": (
                    "Graph records a transporter relationship "
                    f"with {gene['symbol']}, but does not establish "
                    "the claimed gene-expression or receptor mechanism."
                ),
            }

    return original


claims = [
    {
        "type": "drug_gene",
        "text": (
            "Losartan changes SLC22A12 gene expression "
            "through its receptor mechanism."
        ),
        "evidence": ["G1"],
    },
    {
        "type": "drug_gene",
        "text": "Losartan has a transporter relationship with SLC22A12.",
        "evidence": ["G1"],
    },
]

for claim in claims:
    print("\nCLAIM:", claim["text"])
    print("Original:", graph_check(claim, pack))
    print("Safer:", safer_graph_check(claim, pack))
