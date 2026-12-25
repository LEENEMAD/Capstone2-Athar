"""Read-only dataset-wide ATHAR release audit.

    python tools/athar_release_check.py
    python tools/athar_release_check.py --require-full-phase5
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path


def audit(root: Path, require_full_phase5: bool = False) -> dict:
    errors, warnings = [], []

    def load(rel: str, required: bool = False):
        p = root / rel
        if not p.is_file():
            (errors if required else warnings).append(f"Missing {'required ' if required else ''}file: {rel}")
            return None
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            errors.append(f"Cannot read {rel}: {exc}")
            return None

    def records(items, label: str, id_field: str = "candidate_id"):
        output = {}
        if items is None:
            return output
        if not isinstance(items, list):
            errors.append(f"{label} should be a list")
            return output
        for i, r in enumerate(items):
            if not isinstance(r, dict):
                errors.append(f"{label}[{i}] is not an object")
                continue
            key = (f"{r.get('disease_id')}__{r.get('drug_id')}"
                   if id_field == 'pair' else str(r.get(id_field) or ''))
            if not key or 'None' in key or key in output:
                errors.append(f"{label}: missing or duplicated ID {key!r}")
                continue
            output[key] = r
        return output

    p4 = records(load('experiments/explanations/athar_explanations.json', True), 'Phase4', 'pair')
    p5 = records(load('experiments/phase5/athar_phase5.json'), 'Phase5')
    web4 = records(load('ATHAR-web/backend/data/athar_explanations.json'), 'WebsitePhase4', 'pair')
    web5 = records(load('ATHAR-web/backend/data/athar_phase5.json'), 'WebsitePhase5')

    by_disease = defaultdict(list)
    for r in p4.values():
        by_disease[r['disease_id']].append(r)
    for did, group in by_disease.items():
        ranks = [r.get('prediction_rank') for r in group]
        if len(ranks) != len(set(ranks)):
            errors.append(f'{did}: duplicate ranks')
        if sorted(ranks) != list(range(1, len(group) + 1)):
            warnings.append(f'{did}: non-consecutive prediction ranks')
        if len(group) != 10:
            warnings.append(f'{did}: has {len(group)} candidates, expected 10')

    def check_p5(data: dict, label: str, website: bool):
        for key, rec in data.items():
            if key not in p4:
                errors.append(f'{label}: orphan candidate {key}')
            claims = rec.get('claims') or []
            if not isinstance(claims, list):
                errors.append(f'{label} {key}: invalid claims list')
                continue
            ids = [c.get('id') for c in claims]
            if len(ids) != len(set(ids)):
                errors.append(f'{label} {key}: duplicate claim ids')
            flagged = {c.get('id') for c in claims if c.get('status') != 'supported'}
            if set(rec.get('flagged_claims') or []) != flagged:
                warnings.append(f'{label} {key}: flagged claims mismatch')
            if rec.get('status') == 'ok' and not claims:
                warnings.append(f'{label} {key}: ok with no claims')
            supported = ' '.join(c.get('text') or '' for c in claims if c.get('status') == 'supported').strip()
            if website and (rec.get('explanation') or '').strip() != supported:
                errors.append(f'{label} {key}: written explanation not supported-only')
            papers = rec.get('literature') or []
            pmids = {str(p.get('pmid')) for p in papers}
            paper_ids = {str(p.get('id')) for p in papers}
            for claim in claims:
                lc = claim.get('literature_check') or {}
                verdict = lc.get('verdict')
                if verdict in ('supports', 'partially_supports', 'contradicts'):
                    if str(lc.get('pmid')) not in pmids:
                        errors.append(f"{label} {key} {claim.get('id')}: cited PMID missing from literature")
                    if verdict != 'contradicts' and not lc.get('quote'):
                        errors.append(f"{label} {key} {claim.get('id')}: missing supporting quote")
                for ref in claim.get('evidence') or []:
                    if str(ref).startswith('P') and str(ref) not in paper_ids:
                        warnings.append(f"{label} {key} {claim.get('id')}: unknown paper {ref}")

    check_p5(p5, 'Phase5', False)
    check_p5(web5, 'WebsitePhase5', True)
    if web4:
        if set(p4) != set(web4):
            errors.append(f'Website Phase4 keys differ: {len(set(p4)^set(web4))} mismatches')
        for key in set(p4) & set(web4):
            for f in ('prediction_rank', 'model_score'):
                if p4[key].get(f) != web4[key].get(f):
                    errors.append(f'Website Phase4 {key}: changed {f}')
    if web5:
        missing_web = set(p5) - set(web5)
        if missing_web:
            warnings.append(f'Website missing {len(missing_web)} source Phase5 records')
        for key in set(p5) & set(web5):
            src = [(c.get('id'), c.get('status'), c.get('text')) for c in p5[key].get('claims') or []]
            dest = [(c.get('id'), c.get('status'), c.get('text')) for c in web5[key].get('claims') or []]
            if src != dest:
                errors.append(f'Website {key}: validated claims differ from research source')

    def disease_ids(rel):
        path = root / rel
        if not path.is_file():
            warnings.append(f'Missing disease metadata: {rel}')
            return None
        try:
            with path.open(encoding='utf-8-sig', newline='') as f:
                return {row['disease_id'] for row in csv.DictReader(f)}
        except (OSError, ValueError, KeyError) as exc:
            errors.append(f'Cannot parse {rel}: {exc}')
            return None
    d_source = disease_ids('experiments/blends/rankings/selected_diseases.csv')
    d_web = disease_ids('ATHAR-web/backend/data/selected_diseases.csv')
    if d_source is not None and not set(by_disease).issubset(d_source):
        errors.append('Disease metadata missing some Phase4 diseases')
    if d_source is not None and d_web is not None and d_source != d_web:
        errors.append('Website disease metadata IDs differ from source')

    complete = {key for key, r in p5.items() if r.get('status') in ('ok', 'insufficient_evidence')}
    missing = set(p4) - complete
    if missing:
        warnings.append(f'{len(missing)} of {len(p4)} Phase4 candidates do not have completed Phase5 records')
        if require_full_phase5:
            errors.append(f'--require-full-phase5: {len(missing)} candidates incomplete')
    metrics = {
        'phase4_candidates': len(p4), 'diseases': len(by_disease),
        'phase5_records': len(p5), 'phase5_completed': len(set(p4)&complete),
        'phase5_missing_or_unfinished': len(missing),
        'phase5_coverage_percent': round(100*len(set(p4)&complete)/len(p4),2) if p4 else 0,
        'phase5_status': dict(Counter(r.get('status','missing') for r in p5.values())),
        'claim_status': dict(Counter(c.get('status','missing') for r in p5.values() for c in r.get('claims') or [])),
        'confidence': dict(Counter((r.get('confidence') or {}).get('level','missing') for r in p5.values())),
        'website_phase5_records': len(web5),
        'website_coverage_percent': round(100*len(web5)/len(p4),2) if p4 else 0,
    }
    return {'created_at_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'),
            'metrics': metrics, 'errors': errors, 'warnings': warnings,
            'passed_structural_checks': not errors,
            'scope': 'Static consistency only; does not demonstrate biomedical efficacy or validate ranking accuracy.'}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument('--require-full-phase5', action='store_true')
    args = ap.parse_args(argv)
    root = args.root.resolve()
    report = audit(root, args.require_full_phase5)
    target = root / 'experiments/release_audit'
    target.mkdir(parents=True, exist_ok=True)
    (target / 'athar_release_audit.json').write_text(json.dumps(report, indent=2),encoding='utf-8')
    md = ['# ATHAR release audit', '', f"Status: **{'PASS' if report['passed_structural_checks'] else 'FAIL'}**", '',
          '## Project-wide metrics', '']
    md += [f'- **{key.replace("_", " ")}**: {value}' for key, value in report['metrics'].items()]
    for k in ('errors', 'warnings'):
        md += ['', f'## {k.capitalize()} ({len(report[k])})', '']
        md += [f'- {text}' for text in report[k]] or ['- None']
    md += ['', report['scope']]
    (target / 'athar_release_audit.md').write_text('\n'.join(md),encoding='utf-8')
    print(f"Release audit: {'PASS' if report['passed_structural_checks'] else 'FAIL'}")
    print(json.dumps(report['metrics'], indent=2))
    print(f"Errors: {len(report['errors'])}; warnings: {len(report['warnings'])}")
    for item in report['errors'][:10]: print('ERROR:', item)
    for item in report['warnings'][:10]: print('WARNING:', item)
    print('Report:', target / 'athar_release_audit.md')
    if report['errors']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
