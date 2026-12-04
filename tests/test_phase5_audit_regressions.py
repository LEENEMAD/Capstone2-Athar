"""Focused Phase 5 regression cases motivated by the 60-claim audit.

Run from ATHAR repository root:
    python -m pytest tests/test_phase5_audit_regressions.py -q -rx

One test is intentionally marked xfail to document a known limitation:
exact quotations can still be semantically insufficient, especially for
combination-treatment claims. Do not remove xfail until fixed in verify.py.
"""

import pytest

from src.phase5.verify import graph_check, literature_check


@pytest.fixture
def pack():
    return {
        "drug": {"base_name": "capmatinib"},
        "disease": {"name": "renal cell carcinoma"},
        "genes": [
            {
                "id": "G1",
                "symbol": "MET",
                "drug_relation": "INHIBITOR",
                "mechanisms": [],
                "mechanism_truncated": False,
            },
            {
                "id": "G2",
                "symbol": "ABCB1",
                "drug_relation": "TRANSPORTER",
                "mechanisms": [],
                "mechanism_truncated": False,
            },
        ],
    }


def claim(claim_type, text, evidence):
    return {"type": claim_type, "text": text, "evidence": evidence}


def test_correct_drug_gene_citation_is_supported(pack):
    result = graph_check(claim("drug_gene", "Capmatinib inhibits MET.", ["G1"]), pack)
    assert result["result"] == "supports"


def test_wrong_drug_gene_citation_is_not_supported(pack):
    result = graph_check(claim("drug_gene", "Capmatinib inhibits MET.", ["G2"]), pack)
    assert result["result"] != "supports"


def test_wrong_gene_disease_citation_is_not_supported(pack):
    result = graph_check(
        claim("gene_disease", "MET is associated with renal cell carcinoma.", ["G2"]), pack
    )
    assert result["result"] != "supports"


def test_recorded_association_is_not_proof_of_causation(pack):
    result = graph_check(
        claim("gene_disease", "MET causes renal cell carcinoma.", ["G1"]), pack
    )
    assert result["result"] != "supports"


def test_transporter_relationship_is_not_inhibition(pack):
    result = graph_check(
        claim("drug_gene", "Capmatinib inhibits ABCB1.", ["G2"]), pack
    )
    assert result["result"] != "supports"


class IncorrectlySupportiveJudge:
    """Simulates the sort of overconfident LLM verdict the audit revealed."""

    def complete_json(self, system, user, max_tokens=400):
        return {
            "verdict": "supports",
            "pmid": "1795011",
            "quote": (
                "Among 29 patients treated with interferon alpha, vindesine, and "
                "ifosfamide, the objective response rate was 24.1%."
            ),
            "reason": "The study reports a 24.1% response rate.",
        }


def test_combination_outcome_must_not_prove_monotherapy():
    paper = {
        "id": "P1",
        "pmid": "1795011",
        "title": "Combination therapy for renal cancer",
        "abstract": (
            "Among 29 patients treated with interferon alpha, vindesine, and "
            "ifosfamide, the objective response rate was 24.1%."
        ),
    }
    candidate_claim = claim(
        "literature",
        "Ifosfamide alone achieved a 24.1% objective response rate in renal cancer.",
        ["P1"],
    )
    result = literature_check(
        candidate_claim, [paper], IncorrectlySupportiveJudge(), None, False
    )
    assert result["verdict"] != "supports"
