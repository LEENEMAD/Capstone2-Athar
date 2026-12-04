"""Fixed-response regression tests for clear Phase 5 study-context mismatches.

These tests do NOT measure the real judge's accuracy or the 60-claim audit rate.
"""

from src.phase5.verify import literature_check


class OverconfidentJudge:
    def __init__(self, pmid, quote):
        self.pmid, self.quote = pmid, quote

    def complete_json(self, system, user, max_tokens=400):
        return {'verdict': 'supports', 'pmid': self.pmid, 'quote': self.quote,
                'reason': 'Verbatim text was found, therefore supported.'}


def evaluate(claim_text, quote, *, target=None, title='Biomedical study'):
    paper = {'id': 'P1', 'pmid': '99900001', 'title': title, 'abstract': quote}
    claim = {'type': 'literature', 'text': claim_text, 'evidence': ['P1']}
    if target:
        claim['_target_disease'] = target
    return literature_check(claim, [paper], OverconfidentJudge('99900001', quote), None, False)


def test_mouse_evidence_does_not_prove_human_outcomes():
    quote = 'Capmatinib improved survival in mouse models of renal cell carcinoma.'
    result = evaluate('Capmatinib improved survival in patients with renal cell carcinoma.', quote)
    assert result['verdict'] != 'supports'
    assert result.get('context_attribution_warning') is True


def test_correctly_described_preclinical_result_can_be_supported():
    quote = 'Capmatinib improved survival in mouse models of renal cell carcinoma.'
    assert evaluate(quote, quote)['verdict'] == 'supports'


def test_human_study_with_matching_outcome_can_be_supported():
    quote = 'Capmatinib improved survival in patients with renal cell carcinoma.'
    assert evaluate(quote, quote, target='renal cell carcinoma')['verdict'] == 'supports'


def test_outcome_in_different_cancer_does_not_prove_target_cancer_benefit():
    quote = 'Capmatinib improved survival in patients with non-small-cell lung cancer.'
    result = evaluate('Capmatinib improved survival in patients with renal cell carcinoma.',
                      quote, target='renal cell carcinoma')
    assert result['verdict'] != 'supports'
    assert result.get('context_attribution_warning') is True


def test_ongoing_study_is_not_completed_efficacy_result():
    quote = ('We describe an ongoing study of aerosolized gemcitabine for patients '
             'with solid tumors and lung metastases.')
    result = evaluate('Aerosolized gemcitabine has demonstrated safe and feasible treatment '
                      'of lung metastases.', quote)
    assert result['verdict'] != 'supports'
    assert result.get('context_attribution_warning') is True


def test_ongoing_study_may_be_reported_as_ongoing():
    quote = ('We describe an ongoing study of aerosolized gemcitabine for patients '
             'with solid tumors and lung metastases.')
    assert evaluate(quote, quote)['verdict'] == 'supports'


def test_abstract_with_mouse_and_patient_outcomes_is_not_automatically_rejected():
    quote = ('Capmatinib improved survival in patients with renal cell carcinoma, '
             'following earlier experiments in mouse models.')
    result = evaluate('Capmatinib improved survival in patients with renal cell carcinoma.',
                      quote, target='renal cell carcinoma')
    assert result['verdict'] == 'supports'

class AlwaysSupportSentenceJudge:
    def complete_json(self, system, user, max_tokens=400):
        return {
            'verdict': 'supports', 'drug_match': True,
            'population_match': True, 'outcome_match': True,
            'direction_match': True, 'reason': 'Overconfident semantic judge',
        }


def test_sentence_judge_still_downgrades_preclinical_human_mismatch(monkeypatch):
    monkeypatch.setenv('ATHAR_SENTENCE_JUDGE', '1')
    quote = 'Capmatinib improved survival in mouse models of renal cell carcinoma.'
    paper = {'id': 'P1', 'pmid': '99900001', 'title': 'Mouse study', 'abstract': quote}
    claim = {'type': 'literature',
             'text': 'Capmatinib improved survival in patients with renal cell carcinoma.',
             'evidence': ['P1']}
    result = literature_check(claim, [paper], AlwaysSupportSentenceJudge(), None, False)
    assert result['verdict'] == 'partially_supports'
    assert result['context_attribution_warning'] is True


def test_sentence_judge_keeps_genuine_human_evidence(monkeypatch):
    monkeypatch.setenv('ATHAR_SENTENCE_JUDGE', '1')
    quote = 'Capmatinib improved survival in patients with renal cell carcinoma.'
    paper = {'id': 'P1', 'pmid': '99900001', 'title': 'Human study', 'abstract': quote}
    claim = {'type': 'literature', 'text': quote, 'evidence': ['P1']}
    result = literature_check(claim, [paper], AlwaysSupportSentenceJudge(), None, False)
    assert result['verdict'] == 'supports'


def test_different_patient_disease_in_quote_overrules_broad_paper_title():
    quote = 'Capmatinib improved survival in patients with non-small-cell lung cancer.'
    result = evaluate(
        'Capmatinib improved survival in patients with renal cell carcinoma.', quote,
        target='renal cell carcinoma', title='Capmatinib in renal cell carcinoma and lung cancer',
    )
    assert result['verdict'] == 'partially_supports'
    assert result['context_attribution_warning'] is True
