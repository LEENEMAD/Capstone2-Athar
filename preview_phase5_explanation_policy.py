"""Safely preview (without applying) the Step 48 output policy on saved records.

Run from ATHAR root: python preview_phase5_explanation_policy.py
This only reads experiments/phase5/athar_phase5.json by default.
"""
from __future__ import annotations
import argparse
import json
from collections import Counter
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path,
                        default=Path('experiments/phase5/athar_phase5.json'))
    args = parser.parse_args()
    path = args.source
    if not path.is_file():
        raise SystemExit(f'Source not found: {path}')
    records = json.loads(path.read_text(encoding='utf-8'))
    counts = Counter()
    examples = []
    for r in records:
        claims = r.get('claims') or []
        supported_only = ' '.join(c['text'] for c in claims
                                  if c.get('status') == 'supported') or None
        if supported_only != r.get('explanation'):
            counts['changed_explanations'] += 1
            if len(examples) < 5:
                examples.append(r.get('candidate_id', '?'))
        if r.get('explanation') and supported_only is None:
            counts['would_become_empty'] += 1
        if any(c.get('status') == 'partially_supported' for c in claims):
            counts['records_with_partials'] += 1
        counts['partial_claims'] += sum(c.get('status') == 'partially_supported'
                                        for c in claims)
    print(f'Checked saved records: {len(records)}')
    print(f'Explanations that would change: {counts["changed_explanations"]}')
    print(f'Explanations that would become empty: {counts["would_become_empty"]}')
    print(f'Records containing partial claims: {counts["records_with_partials"]}')
    print(f'Individual partially supported claims: {counts["partial_claims"]}')
    print('Example affected candidate IDs: ' + ', '.join(examples))
    print('READ-ONLY PREVIEW: no files changed. Existing website exports are unchanged.')


if __name__ == '__main__':
    main()
