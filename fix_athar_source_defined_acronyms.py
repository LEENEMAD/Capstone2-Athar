"""ATHAR Phase 5: narrowly resolve article-defined disease acronyms.

Run from project root:
  python fix_athar_source_defined_acronyms.py
  python fix_athar_source_defined_acronyms.py --apply

Adds a conservative post-judge check to src/phase5/verify.py. Does NOT
modify guards.py, cached PubMed data, research results, or website exports.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import re
import shutil

TARGET = Path('src/phase5/verify.py')
TEST_TARGET = Path('tests/test_phase5_disease_acronyms.py')
TAG = 'def _athar_source_defined_disease_acronyms('
HOOK = 'status, reason = decide(graph, lit, problems, hype, claim.get("type", ""))'
HELPER = '''def _athar_source_defined_disease_acronyms(
    problems: list[str], claim_text: str, disease_name: str,
    lit: dict, papers: list[dict],
) -> list[str]:
    """Resolve ONLY explicit, disease-matching acronyms from verified cited abstracts.

    Never whitelist all article tokens. This only removes a lexical entity error;
    it does not change literature_check's verdict or the clinical evidence rules.
    """
    if not problems or lit.get("verdict") not in ("supports", "partially_supports"):
        return problems
    pmid = str(lit.get("pmid") or "").strip()
    quote = str(lit.get("quote") or "").strip()
    paper = next((p for p in papers if str(p.get("pmid") or "") == pmid), None)
    if not paper or not quote or not quote_in_abstract(quote, paper):
        return problems

    important = set(re.findall(r"[a-z]+", (disease_name or "").lower())) - {
        "a", "an", "and", "the", "of", "in", "type", "cell", "cells", "b", "t",
    }
    if len(important) < 2:
        return problems

    source = str(paper.get("title") or "") + " " + str(paper.get("abstract") or "")
    # A source must actually DEFINE the abbreviation: Full disease name (ABC).
    definitions = list(re.finditer(r"\\(\\s*([A-Z][A-Z0-9-]{2,20})\\s*\\)", source))
    unresolved = []
    for token in problems:
        # Guard's unknown entity tokens are uppercase; refuse unusual tokens.
        if not re.fullmatch(r"[A-Z][A-Z0-9-]{2,20}", token):
            unresolved.append(token)
            continue
        target_acronym = re.sub(r"[^A-Z0-9]", "", token.upper())
        matched = False
        for definition in definitions:
            if re.sub(r"[^A-Z0-9]", "", definition.group(1).upper()) != target_acronym:
                continue
            # Look only just before this abbreviation, never elsewhere in paper.
            before = source[max(0, definition.start() - 180):definition.start()]
            words = re.findall(r"[A-Za-z]+", before)
            for count in range(2, min(12, len(words)) + 1):
                expansion = words[-count:]
                if "".join(w[0].upper() for w in expansion) != target_acronym:
                    continue
                expanded_terms = {w.lower() for w in expansion}
                overlap = important & expanded_terms
                if len(overlap) >= 2 and len(overlap) / len(important) >= 0.6:
                    matched = True
                    break
            if matched:
                break
        if not matched:
            unresolved.append(token)
    return unresolved


'''
CALL = '''        # Resolve only article-defined disease acronyms in a VERIFIED supporting paper.
        # This does not change evidence verdicts or bypass the clinical-policy checks.
        if problems and claim.get("type") == "literature":
            problems = _athar_source_defined_disease_acronyms(
                problems, claim.get("text", ""),
                (pack.get("disease") or {}).get("name", ""), lit, papers,
            )

        '''


TEST_CONTENT = r'''# Focused regression tests for source-defined clinical acronyms.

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
'''


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--apply', action='store_true', help='Back up verify.py and apply change')
    args = ap.parse_args()
    if not TARGET.is_file():
        raise SystemExit(f'ERROR: missing {TARGET}; run from the ATHAR root folder.')
    orig = TARGET.read_text(encoding='utf-8')
    if TAG in orig:
        print('ALREADY APPLIED: source-defined acronym validation is installed.')
        return
    if orig.count(HOOK) != 1:
        raise SystemExit('STOPPED: exact validation hook not found once. No files changed.\n'
                         'Please share the end of validate_claims() from verify.py.')
    if 'def quote_in_abstract(' not in orig:
        raise SystemExit('STOPPED: expected quote verifier not found; no files changed.')
    if 'def validate_claims(' not in orig:
        raise SystemExit('STOPPED: expected validation function not found; no files changed.')
    # Insert helper immediately before main entrypoint and call just before final decision.
    result = orig.replace('def validate_claims(', HELPER + 'def validate_claims(', 1)
    result = result.replace(HOOK, CALL + HOOK, 1)
    compile(result, str(TARGET), 'exec')
    if not args.apply:
        print('PREVIEW ONLY: eligible for a conservative source-defined acronym fix.')
        print('File:', TARGET)
        print('No files changed. Run with --apply to create backup and install.')
        return
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    backup = TARGET.with_name(f'verify_before_disease_acronym_{stamp}.py.bak')
    shutil.copy2(TARGET, backup)
    TARGET.write_text(result, encoding='utf-8')
    if not TEST_TARGET.exists():
        TEST_TARGET.parent.mkdir(parents=True, exist_ok=True)
        TEST_TARGET.write_text(TEST_CONTENT, encoding='utf-8')
        print('NEW TESTS:', TEST_TARGET)
    print('BACKUP:', backup)
    print('UPDATED:', TARGET)
    print('Original claim results remain untouched.')
    print('NEXT: python -m pytest tests\\test_phase5.py tests\\test_source_aware_guards.py tests\\test_phase5_disease_acronyms.py -q')


if __name__ == '__main__':
    main()
