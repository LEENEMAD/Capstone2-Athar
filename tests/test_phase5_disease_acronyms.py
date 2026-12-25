# Focused regression tests for source-defined clinical acronyms.

from src.phase5.verify import _athar_source_defined_disease_acronyms


PAPER = {
    "pmid": "37217509",
    "title": "Dasatinib overcomes glucocorticoid resistance in B-cell acute lymphoblastic leukemia.",
    "abstract": (
        "Resistance to glucocorticoids (GC) is associated with increased risk of relapse "
        "in B-cell progenitor acute lymphoblastic leukemia (BCP-ALL). "
        "Dasatinib plus glucocorticoids increased cell death in vitro and reduced leukemia burden "
        "in a preclinical mouse model."
    ),
}
LIT = {
    "verdict": "supports",
    "pmid": "37217509",
    "quote": (
        "Dasatinib plus glucocorticoids increased cell death in vitro and reduced leukemia burden "
        "in a preclinical mouse model."
    ),
}


def resolve(lit=None, papers=None, disease="B-cell acute lymphoblastic leukemia", problem="BCP-ALL"):
    return _athar_source_defined_disease_acronyms(
        [problem], "Dasatinib in BCP-ALL", disease,
        LIT if lit is None else lit, [PAPER] if papers is None else papers,
    )


def test_valid_source_defined_disease_acronym():
    assert resolve() == []


def test_unrelated_unknown_entity_remains_rejected():
    assert resolve(problem="XYZ1") == ["XYZ1"]


def test_unverified_quote_cannot_whitelist_name():
    assert resolve(lit={**LIT, "quote": "A nonexistent quote."}) == ["BCP-ALL"]


def test_missing_cited_paper_cannot_whitelist_name():
    assert resolve(lit={**LIT, "pmid": "99999999"}) == ["BCP-ALL"]


def test_no_support_cannot_whitelist_name():
    assert resolve(lit={**LIT, "verdict": "no_support"}) == ["BCP-ALL"]


def test_wrong_disease_cannot_whitelist_name():
    assert resolve(disease="lung carcinoma") == ["BCP-ALL"]
