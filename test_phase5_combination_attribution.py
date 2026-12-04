"""Tests for ATHAR's deterministic combination-treatment attribution safeguard."""

import pytest

from src.phase5.verify import literature_check


class FixedJudge:
    def __init__(self, quote: str):
        self.quote = quote

    def complete_json(self, system, user, max_tokens=400):
        return {
            "verdict": "supports",
            "pmid": "1795011",
            "quote": self.quote,
            "reason": "Overconfident LLM answer for regression testing.",
        }


def check(claim_text, quote, title="Renal carcinoma treatment study"):
    paper = {"id": "P1", "pmid": "1795011", "title": title, "abstract": quote}
    claim = {"type": "literature", "text": claim_text, "evidence": ["P1"]}
    return literature_check(claim, [paper], FixedJudge(quote), None, False)


def test_audit_ifosfamide_response_cannot_be_attributed_to_monotherapy():
    quote = (
        "Among 29 evaluable patients with progressive metastatic renal cell cancer "
        "treated by interferon alpha 2b in combination with vindesine and ifosfamide, "
        "we have observed an objective response rate of 24.1%."
    )
    result = check(
        "Ifosfamide has shown efficacy in the treatment of renal cell carcinoma, "
        "with an objective response rate of 24.1%.",
        quote,
        title="Ifosfamide, vindesine and interferon combination chemotherapy",
    )
    assert result["verdict"] == "partially_supports"
    assert result["combination_attribution_warning"] is True


def test_explicit_single_agent_claim_with_combination_quote_is_rejected():
    quote = (
        "Among 29 patients treated with interferon alpha, vindesine, and ifosfamide, "
        "the objective response rate was 24.1%."
    )
    result = check(
        "Ifosfamide alone achieved a 24.1% objective response rate in renal cancer.",
        quote,
        title="Combination therapy for renal cancer",
    )
    assert result["verdict"] == "no_support"


def test_accurate_combination_outcome_claim_can_be_supported():
    quote = (
        "Among 29 patients treated with interferon alpha, vindesine, and ifosfamide, "
        "the objective response rate was 24.1%."
    )
    result = check(
        "The combination of ifosfamide, vindesine, and interferon alpha yielded "
        "a 24.1% objective response rate in renal cancer.",
        quote,
        title="Combination therapy for renal cancer",
    )
    assert result["verdict"] == "supports"


def test_single_agent_study_is_not_downgraded():
    quote = "Ifosfamide alone achieved a 24.1% objective response rate in renal cancer."
    result = check("Ifosfamide alone achieved a 24.1% objective response rate in renal cancer.", quote)
    assert result["verdict"] == "supports"


def test_single_agent_subgroup_can_be_supported_even_in_combination_trial():
    quote = "Ifosfamide monotherapy achieved a 24.1% objective response rate in renal cancer."
    result = check(
        "Ifosfamide monotherapy achieved a 24.1% objective response rate in renal cancer.",
        quote,
        title="Combination therapy versus single-agent therapy",
    )
    assert result["verdict"] == "supports"


def test_valid_non_outcome_claim_is_not_downgraded_by_paper_title():
    quote = "Ifosfamide is an alkylating chemotherapeutic agent used in oncology."
    result = check(
        "Ifosfamide is an alkylating chemotherapeutic agent used in oncology.",
        quote,
        title="Combination chemotherapy and targeted therapy",
    )
    assert result["verdict"] == "supports"


def test_joint_independent_effect_still_supported_without_combination_evidence():
    quote = "Both DrugA and DrugB independently reduced IL-6 production in cultured cells."
    result = check("DrugB reduced IL-6 production in cultured cells.", quote)
    assert result["verdict"] == "supports"
