"""Tests for the narrow audit replay fix (does not change ATHAR's validator)."""
from athar_audit_replay_v2 import enforce_quote_drug_check


def test_reject_named_drug_absent_from_quote():
    response, flagged = enforce_quote_drug_check(
        {'text': 'Avelumab has clinical benefit in prostate cancer.'},
        {'verdict': 'supports', 'quote': 'Checkpoint inhibitors have shown clinical benefit in cancers.'},
        'avelumab')
    assert flagged and response['verdict'] == 'no_support'


def test_keep_named_drug_present_in_quote():
    response, flagged = enforce_quote_drug_check(
        {'text': 'Avelumab inhibits target X.'},
        {'verdict': 'supports', 'quote': 'Avelumab inhibits target X in this model.'},
        'avelumab')
    assert not flagged and response['verdict'] == 'supports'


def test_keep_nonaffirmative_verdict():
    response, flagged = enforce_quote_drug_check(
        {'text': 'Sulfamethoxazole treats disease.'},
        {'verdict': 'no_support', 'quote': ''}, 'sulfamethoxazole')
    assert not flagged and response['verdict'] == 'no_support'


def test_preserve_claim_not_naming_candidate_drug():
    response, flagged = enforce_quote_drug_check(
        {'text': 'An immune checkpoint inhibitor may have activity.'},
        {'verdict': 'supports', 'quote': 'These inhibitors were studied in phase II.'},
        'avelumab')
    assert not flagged and response['verdict'] == 'supports'


def test_partially_supported_claim_rejected_without_drug_name_in_quote():
    response, flagged = enforce_quote_drug_check(
        {'text': 'Avelumab may be helpful.'},
        {'verdict': 'partially_supports', 'quote': 'A study reports activity.'},
        'avelumab')
    assert flagged and response['verdict'] == 'no_support'
