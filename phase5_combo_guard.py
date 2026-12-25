# This module is inserted into ATHAR src/phase5/verify.py by the patch script.
# Intentionally narrow: it detects a combination attribution problem, not general scientific support.

_COMBINATION_MARKER = re.compile(
    r"\b(?:in combination with|combination(?:\s+(?:chemotherapy|therapy|treatment|regimen))?|"
    r"combined with|co[- ]administered|co[- ]treated|together with|alongside|plus)\b",
    re.IGNORECASE,
)
_REGIMEN_LIST = re.compile(
    r"\b(?:treated|received|receiving|administered)\s+(?:with|by)\s+"
    r"[^.;]{3,120}?,\s*[^.;]{2,100}?\band\b",
    re.IGNORECASE,
)
_SINGLE_AGENT = re.compile(r"\b(?:alone|monotherapy|single[- ]agent|independently)\b", re.IGNORECASE)
_OUTCOME_CLAIM = re.compile(
    r"\b(?:response\s+rates?|objective\s+responses?|overall\s+responses?|"
    r"remission|efficac\w*|effective|survival|progression[- ]free|benefit\w*|"
    r"clinical\s+activity|clinical\s+outcome\w*|improv\w*|treat\w*)\b",
    re.IGNORECASE,
)


def _combination_attribution_guard(result: dict, claim: dict, paper: dict) -> dict:
    """Prevent an accepted quote about a regimen from proving single-drug efficacy.

    Conservative rule: only downgrade clinical-outcome claims when the quoted
    result or article title explicitly signals combination treatment, and the
    claim fails to acknowledge that combination. This does NOT determine
    whether the source is clinically credible or otherwise entails the claim.
    """
    if result.get("verdict") != "supports":
        return result
    claim_text = str(claim.get("text") or "")
    quote = str(result.get("quote") or "")
    title = str(paper.get("title") or "")

    if not _OUTCOME_CLAIM.search(claim_text):
        return result
    if not (_COMBINATION_MARKER.search(quote) or _REGIMEN_LIST.search(quote)
            or _COMBINATION_MARKER.search(title)):
        return result
    # A quoted monotherapy result is not automatically disqualified just
    # because it appears in a trial that also investigated combinations.
    if _SINGLE_AGENT.search(quote):
        return result
    # Claim already says the benefit is of a combination, not an individual agent.
    if _COMBINATION_MARKER.search(claim_text):
        return result

    explicit_single_agent = bool(_SINGLE_AGENT.search(claim_text))
    return {
        **result,
        "verdict": "no_support" if explicit_single_agent else "partially_supports",
        "detail": (
            "Combination-attribution safeguard: the cited result describes a multi-drug "
            "regimen and does not establish this outcome for the named drug alone. "
            "State the actual combination and its study context."
        ),
        "combination_attribution_warning": True,
    }
