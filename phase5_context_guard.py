# ATHAR Phase 5 context checks. Inserted into verify.py by apply_phase5_context_fix.py.
# These are narrow checks for clear attribution mismatches; not a substitute for
# semantic study appraisal, PubMed evaluation, or independent human review.

_HUMAN_OUTCOME = re.compile(
    r"\b(?:patients?|people with|humans?|clinical (?:efficacy|benefit|outcomes?|responses?)|"
    r"safe (?:and|&) (?:feasible|effective)|feasible (?:and|&) safe|"
    r"safe for treat(?:ing|ment)|(?:improved|increased|prolonged|reduced) (?:patient|clinical))\b",
    re.IGNORECASE,
)
_PRECLINICAL_ONLY = re.compile(
    r"\b(?:mice|mouse models?|murine|rat models?|rodent(?:s| models?)?|"
    r"cell lines?|cultured cells?|in vitro|xenografts?|organoids?)\b",
    re.IGNORECASE,
)
_HUMAN_IN_QUOTE = re.compile(
    r"\b(?:patients?|people with|human participants|clinical trial|randomi[sz]ed trial|"
    r"phase [iIvVxX]+ (?:study|trial)|human subjects?)\b",
    re.IGNORECASE,
)
_COMPLETED_RESULT = re.compile(
    r"\b(?:has (?:shown|demonstrated)|have (?:shown|demonstrated)|"
    r"is (?:safe|effective|feasible)|was (?:safe|effective|feasible)|"
    r"improved|reduced|increased|response rates?|achieved|demonstrated)\b",
    re.IGNORECASE,
)
_ONGOING_ONLY = re.compile(
    r"\b(?:ongoing study|ongoing trial|planned study|planned trial|"
    r"will (?:investigate|evaluate|assess|study)|aims? to (?:investigate|evaluate|assess))\b",
    re.IGNORECASE,
)
# Disease names are not inferred from terminology alone. An explicit patient
# population naming an incompatible condition triggers a downgrade, but absence
# of a disease name does not prove a mismatch (acronyms/synonyms are common).
_EXPLICIT_PATIENT_DISEASE = re.compile(
    r"\b(?:patients?|people|adults|children) with\s+"
    r"(?:(?:newly diagnosed|advanced|metastatic|refractory|relapsed|"
    r"previously treated|untreated|non[- ]small[- ]cell|small[- ]cell|"
    r"stage [ivx0-9]+)\s+){0,5}"
    r"([a-z][a-z0-9 -]{0,80}?(?:cancer|carcinoma|lymphoma|leukemia|sarcoma|"
    r"glioblastoma|melanoma))\b",
    re.IGNORECASE,
)


def _context_attribution_guard(result: dict, claim: dict, paper: dict) -> dict:
    """Downgrade clear source-context overclaims while retaining exact quotes.

    Rules intentionally require explicit language, so they miss subtler cases.
    Only full support is downgraded; this does not override contradictions.
    """
    if result.get('verdict') != 'supports':
        return result
    claim_text = str(claim.get('text') or '')
    quote = str(result.get('quote') or '')
    reason = None

    if (_HUMAN_OUTCOME.search(claim_text) and _PRECLINICAL_ONLY.search(quote)
            and not _HUMAN_IN_QUOTE.search(quote)):
        reason = ('Study-context safeguard: the quoted result is preclinical and '
                  'does not establish the claimed human outcome.')

    if (reason is None and _COMPLETED_RESULT.search(claim_text)
            and _ONGOING_ONLY.search(quote)
            and not _COMPLETED_RESULT.search(quote)):
        reason = ('Study-context safeguard: a planned or ongoing study does not '
                  'establish a completed result.')

    target = str(claim.get('_target_disease') or '').strip()
    if reason is None and target and _contains_phrase(claim_text, target):
        if _HUMAN_OUTCOME.search(claim_text):
            m = _EXPLICIT_PATIENT_DISEASE.search(quote)
            if m and not _contains_phrase(quote, target):
                reason = ('Disease-context safeguard: the quote reports patients '
                          'with a different named disease, not the claimed disease.')

    if reason:
        return {**result, 'verdict': 'partially_supports',
                'detail': reason, 'context_attribution_warning': True}
    return result
