#!/usr/bin/env python3
"""Replay ATHAR deterministic Phase 5 safeguards including the endpoint guard.

IMPORTANT: this is NOT an LLM rerun. It reuses old saved judge responses and
quotes; newly modified model prompts and retrieval are NOT evaluated.
No model calls, no network calls, no writes to ATHAR source or dataset paths.

Run from ATHAR repository root:
    python tools/audit_replay/athar_audit_replay_v3.py --audit experiments/audit_replay/input_first_audit/audit_sample.csv
"""
from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repository root

from src.phase5.evidence import build_evidence_pack, allowed_terms
from src.phase5.guards import unknown_entities, overclaims, source_backed_unknown_entities
from src.phase5.verify import (
    SUPPORTED, decide, graph_check, classify_study, _contains_phrase,
    _combination_attribution_guard, _context_attribution_guard, _endpoint_attribution_guard,
)

DEFAULT_AUDIT = (Path('experiments/audit_replay/input_first_audit/audit_sample.csv'),
                 Path('experiments/phase5/audit/audit_sample.csv'),
                 Path('audit_sample.csv'))


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def _parse_args():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument('--audit', type=Path, help='Labelled original 60-claim audit CSV')
    p.add_argument('--phase4', type=Path, default=Path('ATHAR-web/backend/data/athar_explanations.json'))
    p.add_argument('--phase5', type=Path, default=Path('ATHAR-web/backend/data/athar_phase5.json'))
    p.add_argument('--out', type=Path, default=Path('experiments/audit_replay/output_v3'),
                   help='Separate output directory (never original audit directory)')
    return p.parse_args()


def _choose_audit(specified: Path | None) -> Path:
    if specified is not None:
        return specified
    return next((p for p in DEFAULT_AUDIT if p.is_file()), DEFAULT_AUDIT[0])


def _paper_for(record: dict, pmid: object) -> dict | None:
    return next((p for p in record.get('literature', [])
                 if str(p.get('pmid', '')) == str(pmid or '')), None)


def _guard_saved_response(response: dict, claim: dict, record: dict, disease: str) -> dict:
    """Run only deterministic post-judgment guards on a SAVED judge decision.

    Assumes (without rechecking) that the original run verified the quotation.
    """
    result = copy.deepcopy(response)
    if result.get('verdict') != 'supports':
        return result
    paper = _paper_for(record, result.get('pmid'))
    if paper is None:
        return result
    augmented = {**claim, '_target_disease': disease}
    result = _combination_attribution_guard(result, augmented, paper)
    result = _context_attribution_guard(result, augmented, paper)
    return _endpoint_attribution_guard(result, augmented, paper)



def enforce_quote_drug_check(claim: dict, lit: dict, drug: str) -> tuple[dict, bool]:
    """Mirror the conservative lexical check in verify.validate_claims().

    Do NOT treat the result as a semantic assessment: a valid sentence can
    refer to the drug via a pronoun or a combination regimen name.
    """
    if (drug and lit.get('verdict') in ('supports', 'partially_supports')
            and _contains_phrase(claim.get('text', ''), drug)
            and not _contains_phrase(lit.get('quote', ''), drug)):
        return ({**lit, 'verdict': 'no_support',
                 'detail': 'supporting quotation does not explicitly mention the candidate drug'}, True)
    return lit, False


def _replay_hypothesis(claim: dict, old_lit: dict, record: dict, disease: str) -> tuple[dict, list[str]]:
    """Reaggregate recorded per-paper verdicts after checking their saved quotes."""
    studies = old_lit.get('studies') or []
    if not studies:
        # Legacy hypothesis not decomposed by study: check only saved leading quote.
        return _guard_saved_response(old_lit, claim, record, disease), ['No saved per-study findings']
    adjusted = []
    flags = []
    for study in studies:
        original = {'verdict': study.get('verdict', 'no_support'),
                    'pmid': study.get('pmid'), 'quote': study.get('quote', '')}
        tested = _guard_saved_response(original, claim, record, disease)
        finding = classify_study(tested)
        adjusted.append({**study, 'verdict': tested['verdict'], 'finding': finding})
        if tested.get('combination_attribution_warning'):
            flags.append('combination')
        if tested.get('context_attribution_warning'):
            flags.append('context')
    found = {kind: [s for s in adjusted if s['finding'] == kind]
             for kind in ('benefit', 'negative', 'limited')}
    if found['benefit'] and found['negative']:
        verdict, lead = 'mixed', found['benefit'][0]
    elif found['benefit']:
        verdict, lead = 'supports', found['benefit'][0]
    elif found['negative']:
        verdict, lead = 'contradicts', found['negative'][0]
    elif found['limited']:
        verdict, lead = 'partially_supports', found['limited'][0]
    else:
        verdict, lead = 'no_support', None
    result = {**old_lit, 'verdict': verdict,
              'pmid': lead.get('pmid') if lead else None,
              'quote': lead.get('quote', '') if lead else '',
              'studies': adjusted}
    return result, flags


def evaluate_row(audit: dict, phase4: dict, phase5: dict) -> dict:
    rec = phase5
    claim = next((c for c in rec.get('claims', []) if c.get('id') == audit['claim_id']), None)
    if claim is None:
        raise ValueError(f'Missing claim {audit["candidate_id"]}/{audit["claim_id"]}')
    if claim.get('text') != audit['claim'] or claim.get('type') != audit['type']:
        raise ValueError(f'Claim or type changed since audit: {audit["candidate_id"]}/{audit["claim_id"]}')
    if claim.get('status') != SUPPORTED:
        raise ValueError(f'Audited claim not originally supported: {audit["candidate_id"]}/{audit["claim_id"]}')
    pack = build_evidence_pack(phase4)
    graph = graph_check(claim, pack)
    old_lit = claim.get('literature_check') or {'verdict': 'not_checked'}
    flags = []
    if claim.get('type') == 'hypothesis':
        replay_lit, flags = _replay_hypothesis(claim, old_lit, rec, pack['disease']['name'])
    else:
        replay_lit = _guard_saved_response(old_lit, claim, rec, pack['disease']['name'])
        if replay_lit.get('combination_attribution_warning'):
            flags.append('combination')
        if replay_lit.get('context_attribution_warning'):
            flags.append('context')
    # Replay the same quote-drug check used by verify.validate_claims().
    # This lexical safeguard can reject valid anaphora ("it") or drug pairs.
    replay_lit, missing_drug = enforce_quote_drug_check(
        claim, replay_lit, (pack.get('drug') or {}).get('base_name', ''))
    if missing_drug:
        flags.append('missing_drug_in_quote')
    if replay_lit.get('endpoint_attribution_warning'):
        flags.append('endpoint')

    problems = unknown_entities(claim.get('text', ''), allowed_terms(pack))
    hype = overclaims(claim.get('text', ''))
    if problems and claim.get('type') == 'literature' and replay_lit.get('verdict') in ('supports', 'partially_supports'):
        problems = source_backed_unknown_entities(claim.get('text', ''),
                         allowed_terms(pack), replay_lit.get('quote', ''))
    status, reason = decide(graph, replay_lit, problems, hype, claim.get('type', ''))
    label = audit['human_label'].strip().lower()
    if label not in ('correct', 'incorrect'):
        raise ValueError(f'Unlabelled or invalid audit row: {audit["candidate_id"]}/{audit["claim_id"]}')
    note = audit.get('notes', '')
    provisional = ('AI LABEL' in note.upper() and 'reviewer did not settle' in note.lower())
    return {
        'candidate_id': audit['candidate_id'], 'claim_id': audit['claim_id'],
        'type': audit['type'], 'human_label': label,
        'review_status': 'provisional_ai_label' if provisional else 'reviewer_label',
        'original_status': claim['status'], 'original_lit_verdict': old_lit.get('verdict', ''),
        'replay_status': status, 'replay_lit_verdict': replay_lit.get('verdict', ''),
        'changed_from_supported': status != SUPPORTED,
        'included_by_current_explanation_policy': status in ('supported', 'partially_supported'),
        'included_by_supported_only_policy': status == 'supported',
        'guard_flags': ','.join(sorted(set(flags))),
        'graph_result': graph.get('result', ''),
        'replay_reason': reason,
        'claim': audit['claim'],
        'audit_notes': note,
    }


def _summarize(rows: list[dict]) -> dict:
    wrong = [r for r in rows if r['human_label'] == 'incorrect']
    correct = [r for r in rows if r['human_label'] == 'correct']
    downgraded = [r for r in rows if r['replay_status'] != SUPPORTED]
    caught = [r for r in wrong if r['replay_status'] != SUPPORTED]
    false_reject = [r for r in correct if r['replay_status'] != SUPPORTED]
    by_type = {}
    for t in sorted({r['type'] for r in rows}):
        subset = [r for r in rows if r['type'] == t]
        by_type[t] = {
            'audited': len(subset),
            'originally_incorrect': sum(r['human_label'] == 'incorrect' for r in subset),
            'replay_downgraded': sum(r['changed_from_supported'] for r in subset),
            'replay_wrong_claims_downgraded': sum(r['changed_from_supported'] and r['human_label'] == 'incorrect' for r in subset),
            'replay_correct_claims_downgraded': sum(r['changed_from_supported'] and r['human_label'] == 'correct' for r in subset),
        }
    reviewed = [r for r in rows if r['review_status'] == 'reviewer_label']
    return {
        'method': 'offline_saved_judgment_deterministic_replay_v3',
        'disclaimer': ('NOT a fresh validator evaluation. Reuses old LLM decisions and selected quotes. '
                       'Does not reevaluate prompt changes, source retrieval, original quote-to-abstract matching, '
                       'or generated claims. Sample is conditional on original acceptance.'),
        'audited': len(rows), 'originally_accepted': len(rows),
        'labelled_incorrect_original': len(wrong), 'labelled_correct_original': len(correct),
        'original_sample_incorrect_fraction': round(len(wrong) / len(rows), 4),
        'provisional_ai_labels': sum(r['review_status'] == 'provisional_ai_label' for r in rows),
        'reviewer_settled_rows': len(reviewed),
        'reviewer_settled_incorrect': sum(r['human_label'] == 'incorrect' for r in reviewed),
        'replay_downgraded': len(downgraded),
        'replay_downgraded_incorrect': len(caught),
        'replay_downgraded_correct': len(false_reject),
        'replay_incorrect_still_accepted': len(wrong) - len(caught),
        'replay_correct_still_accepted': len(correct) - len(false_reject),
        'incorrect_still_in_written_explanation_under_legacy_policy': sum(
            r['human_label'] == 'incorrect' and r['included_by_current_explanation_policy'] for r in rows),
        'correct_still_in_written_explanation_under_legacy_policy': sum(
            r['human_label'] == 'correct' and r['included_by_current_explanation_policy'] for r in rows),
        'incorrect_in_written_explanation_if_supported_only_policy': sum(
            r['human_label'] == 'incorrect' and r['included_by_supported_only_policy'] for r in rows),
        'correct_in_written_explanation_if_supported_only_policy': sum(
            r['human_label'] == 'correct' and r['included_by_supported_only_policy'] for r in rows),
        'replay_status_counts': dict(Counter(r['replay_status'] for r in rows)),
        'guard_flag_counts': dict(Counter(flag for r in rows for flag in r['guard_flags'].split(',') if flag)),
        'by_type': by_type,
        'examples_downgraded': [
            {'candidate_id': r['candidate_id'], 'claim_id': r['claim_id'],
             'label': r['human_label'], 'status': r['replay_status'],
             'flags': r['guard_flags'], 'reason': r['replay_reason']}
            for r in downgraded
        ],
    }


def main():
    args = _parse_args()
    audit_path = _choose_audit(args.audit)
    for path in (audit_path, args.phase4, args.phase5):
        if not path.is_file():
            raise SystemExit(f'Missing file: {path}. Set --audit, --phase4, or --phase5.')
    root = Path.cwd().resolve()
    output = args.out.resolve()
    audit_parent = audit_path.resolve().parent
    if output == audit_parent or output in (args.phase4.resolve().parent, args.phase5.resolve().parent):
        raise SystemExit('Output must not be placed in a source data directory.')
    if output.exists():
        suffix = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')
        output = output.with_name(output.name + '_' + suffix)
        if output.exists():
            raise SystemExit(f'Output folder exists: {output}; choose --out.')
    with audit_path.open(encoding='utf-8-sig', newline='') as f:
        audit_rows = list(csv.DictReader(f))
    with args.phase4.open(encoding='utf-8') as f:
        p4 = json.load(f)
    with args.phase5.open(encoding='utf-8') as f:
        p5 = json.load(f)
    p4_by = {f"{r['disease_id']}__{r['drug_id']}": r for r in p4}
    p5_by = {r['candidate_id']: r for r in p5}
    result_rows = []
    seen = set()
    for r in audit_rows:
        key = (r['candidate_id'], r['claim_id'])
        if key in seen:
            raise SystemExit(f'Duplicate audit key: {key}')
        seen.add(key)
        if r['candidate_id'] not in p4_by or r['candidate_id'] not in p5_by:
            raise SystemExit(f'Missing candidate: {r["candidate_id"]}')
        result_rows.append(evaluate_row(r, p4_by[r['candidate_id']], p5_by[r['candidate_id']]))
    summary = _summarize(result_rows)
    summary['inputs'] = {str(p): sha256(p) for p in (audit_path, args.phase4, args.phase5)}
    output.mkdir(parents=True, exist_ok=False)
    with (output / 'audit_replay_rows.csv').open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(result_rows[0]))
        writer.writeheader()
        writer.writerows(result_rows)
    (output / 'audit_replay_summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    print('Output:', output)
    print(f"Original audit: {len(result_rows)} accepted; {summary['labelled_incorrect_original']} labelled incorrect; {summary['labelled_correct_original']} correct")
    print(f"Offline deterministic replay: {summary['replay_downgraded_incorrect']} incorrect downgraded, {summary['replay_downgraded_correct']} correct downgraded")
    print(f"Under the updated supported-only explanation policy, {summary['incorrect_in_written_explanation_if_supported_only_policy']} of the {summary['labelled_incorrect_original']} labelled-incorrect claim texts would still qualify in this replay.")
    print('IMPORTANT: This is NOT a measured post-fix false-acceptance rate. No new LLM calls were performed.')


if __name__ == '__main__':
    main()
