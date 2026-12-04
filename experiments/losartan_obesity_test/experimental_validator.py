
import re

from src.phase5.verify import graph_check


def drug_mentioned(text, drug):
    """Check for an explicit drug-name mention."""
    return bool(
        re.search(
            rf"\b{re.escape(drug.lower())}\b",
            text.lower(),
        )
    )


def safer_graph_check(claim, pack):
    """Flag mechanistic overstatements for transporter paths."""
    result = graph_check(claim, pack)

    if claim.get("type") != "drug_gene":
        return result

    cited = set(claim.get("evidence") or [])
    genes = [g for g in pack["genes"] if g["id"] in cited]

    if not genes:
        return result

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
                    f"Graph records a transporter relationship "
                    f"with {gene['symbol']}, but does not "
                    "establish the claimed mechanism."
                ),
            }

    return result


def audit_literature(claim, pack):
    """Audit the verified quotation from the original result."""
    check = claim.get("literature_check") or {}
    verdict = check.get("verdict")

    if verdict not in ("supports", "partially_supports"):
        return None

    quote = check.get("quote") or ""
    drug = pack["drug"]["base_name"]

    if not drug_mentioned(quote, drug):
        return {
            "result": "needs_review",
            "reason": (
                f"The verified quotation does not explicitly "
                f"mention {drug}. Drug-specific support "
                "has not been established."
            ),
        }

    return {
        "result": "requires_semantic_review",
        "reason": (
            "The drug name is present, but the citation "
            "must still substantiate the specific claim."
        ),
    }


def audit_claim(claim, pack):
    original_status = claim["status"]
    graph = safer_graph_check(claim, pack)
    literature = audit_literature(claim, pack)

    flags = []

    if (
        claim.get("type") == "drug_gene"
        and claim.get("graph_check", {}).get("result") == "supports"
        and graph["result"] != "supports"
    ):
        flags.append("graph_mechanism_overstatement")

    if literature and literature["result"] == "needs_review":
        flags.append("drug_identity_not_established")

    return {
        "claim_id": claim["id"],
        "original_status": original_status,
        "experimental_graph": graph["result"],
        "literature_audit": literature,
        "flags": flags,
        "review_required": bool(flags),
    }
