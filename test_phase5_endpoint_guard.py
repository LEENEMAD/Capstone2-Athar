"""Endpoint/quote alignment tests (deterministic; no Ollama calls)."""
from src.phase5.verify import _endpoint_attribution_guard, literature_check


def test_quoted_study_objective_does_not_prove_pfs_improvement():
    claim = {"type":"literature", "text":"Ixabepilone significantly improved progression-free survival in a trial."}
    result = {"verdict":"supports", "quote":"The phase II trial assessed activity of ixabepilone and bevacizumab."}
    checked = _endpoint_attribution_guard(result, claim, {})
    assert checked['verdict'] == 'partially_supports'
    assert checked['endpoint_attribution_warning'] is True


def test_acronym_pfs_matches_expanded_outcome():
    claim = {"type":"literature", "text":"The regimen improved progression-free survival."}
    result = {"verdict":"supports", "quote":"The combination improved PFS after treatment."}
    assert _endpoint_attribution_guard(result, claim, {})['verdict'] == 'supports'


def test_expanded_pfs_matches_acronym_claim():
    claim = {"type":"literature", "text":"The regimen improved PFS."}
    result = {"verdict":"supports", "quote":"The combination improved progression-free survival."}
    assert _endpoint_attribution_guard(result, claim, {})['verdict'] == 'supports'


def test_distinct_survival_endpoints_not_interchanged():
    claim = {"type":"literature", "text":"The treatment improved overall survival."}
    result = {"verdict":"supports", "quote":"Treatment improved progression-free survival in this group."}
    assert _endpoint_attribution_guard(result, claim, {})['verdict'] == 'partially_supports'


def test_non_endpoint_literature_claim_unchanged():
    claim = {"type":"literature", "text":"The drug binds to an enzyme in cells."}
    result = {"verdict":"supports", "quote":"The drug binds to an enzyme in cells."}
    assert _endpoint_attribution_guard(result, claim, {}) == result


def test_existing_no_support_not_rewritten():
    claim = {"type":"literature", "text":"The drug improved progression-free survival."}
    result = {"verdict":"no_support", "quote":""}
    assert _endpoint_attribution_guard(result, claim, {}) == result


def test_graph_support_not_changed_by_literature_guard():
    claim = {"type":"gene_disease", "text":"Gene ABC is associated with disease."}
    result = {"verdict":"supports", "quote":""}
    assert _endpoint_attribution_guard(result, claim, {}) == result


def test_hypothesis_specific_survival_endpoint_needs_quote_evidence():
    claim = {"type":"hypothesis", "text":"Drug may improve overall survival in this disease."}
    result = {"verdict":"supports", "quote":"Drug treatment reduced pain in mice."}
    assert _endpoint_attribution_guard(result, claim, {})['verdict'] == 'partially_supports'


class OverconfidentJudge:
    def complete_json(self, system, user, max_tokens=400):
        return {'verdict':'supports', 'pmid':'99900001',
                'quote':'This trial assessed progression-free survival of drug X versus placebo.',
                'reason':'Good evidence.'}


def test_legacy_judge_calls_endpoint_safeguard():
    # This sentence identifies PFS, so the safeguard appropriately DOES NOT
    # decide whether 'assessed' proves improved PFS; semantic appraisal remains.
    quote='This trial assessed objective response rates for drug X versus placebo.'
    class Judge:
        def complete_json(self, system, user, max_tokens=400):
            return {'verdict':'supports','pmid':'99900001','quote':quote,'reason':'Study objective accepted'}
    claim={'type':'literature','text':'Drug X significantly improved progression-free survival.', 'evidence':['P1']}
    paper={'id':'P1','pmid':'99900001','title':'Drug X trial','abstract':quote}
    result=literature_check(claim,[paper],Judge(),None,False)
    assert result['verdict']=='partially_supports'
    assert result.get('endpoint_attribution_warning') is True


def test_cautious_literature_possibility_kept_without_explicit_endpoint_quote():
    claim = {"type": "literature", "text":
             "Nintedanib demonstrated activity and may improve progression-free survival."}
    result = {"verdict": "supports", "quote":
              "Nintedanib demonstrated activity in relapsed ovarian cancer."}
    assert _endpoint_attribution_guard(result, claim, {})['verdict'] == 'supports'
