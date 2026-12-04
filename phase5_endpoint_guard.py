# Conservative evidence-endpoint alignment safeguard for ATHAR Phase 5.
# This checks only whether the quoted text identifies specific measured outcomes.
# It does NOT establish study quality or scientific truth.

_MEASURED_ENDPOINTS = {
    "progression-free survival": re.compile(r"\b(?:progression[ -]free survival|pfs)\b", re.I),
    "overall survival": re.compile(r"\b(?:overall survival|os)\b", re.I),
    "objective response rate": re.compile(r"\b(?:objective response rates?|orr)\b", re.I),
    "disease-free survival": re.compile(r"\b(?:disease[ -]free survival|dfs)\b", re.I),
    "event-free survival": re.compile(r"\b(?:event[ -]free survival|efs)\b", re.I),
}


def _endpoint_attribution_guard(result: dict, claim: dict, paper: dict) -> dict:
    """Require the *quoted evidence* to name each specific endpoint in a claim.

    A model judge may cite a methods/objectives sentence as if it proves an
    outcome. When a claim makes an endpoint-specific assertion but the quote
    does not even name that endpoint, full support is not justified.

    Downgrade to partial (not contradiction). Independent human/scientific
    evaluation is still necessary; this is intentionally not a clinical judge.
    """
    if result.get('verdict') != 'supports':
        return result
    if claim.get('type') not in ('literature', 'hypothesis'):
        return result
    text = str(claim.get('text') or '')
    quote = str(result.get('quote') or '')
    # Literature statements phrased as a possibility ("may improve PFS")
    # do not assert that PFS actually improved in the cited trial. Do not
    # force a direct PFS result for such cautious, exploratory language.
    # Hypotheses follow the stronger benefit-evidence standard elsewhere.
    if (claim.get('type') == 'literature'
            and re.search(r"\b(?:may|might|could|potentially)\b", text, re.I)
            and not re.search(r"\b(?:significantly|statistically significant)\b", text, re.I)):
        return result
    missing = [label for label, rx in _MEASURED_ENDPOINTS.items()
               if rx.search(text) and not rx.search(quote)]
    if not missing:
        return result
    return {**result, 'verdict': 'partially_supports',
            'endpoint_attribution_warning': True,
            'detail': ('Endpoint-attribution safeguard: cited quotation does not '
                       'identify the claimed endpoint(s): ' + ', '.join(missing) +
                       '. A source sentence describing study aims alone is not '
                       'evidence of observed results.')}
