"""Add conservative study-context checks without overwriting previous safeguards.

Run exactly once from repository root: python apply_phase5_context_fix.py
Requires phase5_context_guard.py alongside this script.
"""
from pathlib import Path

root = Path.cwd()
verify = root / 'src/phase5/verify.py'
test = root / 'tests/test_phase5_study_context.py'
helper = Path(__file__).with_name('phase5_context_guard.py')

if not verify.is_file() or not helper.is_file():
    raise SystemExit('Missing source/helper. Run from ATHAR root, with all patch files together.')
if test.exists():
    raise SystemExit('Study-context tests already exist. Refusing to overwrite.')
source = verify.read_text(encoding='utf-8')
if 'def _context_attribution_guard(' in source:
    raise SystemExit('Study-context guard already installed. Nothing changed.')
if 'def _combination_attribution_guard(' not in source:
    raise SystemExit('Previous combination safeguard missing; refusing to apply out of order.')

anchor = '\ndef literature_check(claim: dict, papers: list[dict], judge: LLMClient | None,'
if source.count(anchor) != 1:
    raise SystemExit('Cannot uniquely find literature_check; no changes made.')
updated = source.replace(anchor, '\n' + helper.read_text(encoding='utf-8') + '\n' + anchor, 1)

# Context gate runs AFTER combination guard for both legacy and experimental routes.
old = '            return _combination_attribution_guard(result, claim, paper)'
new = ('            result = _combination_attribution_guard(result, claim, paper)\n'
       '            return _context_attribution_guard(result, claim, paper)')
if updated.count(old) != 1:
    raise SystemExit('Sentence-judge anchor changed; no changes made.')
updated = updated.replace(old, new, 1)

old = '        result = _combination_attribution_guard(result, claim, paper)\n    return result'
new = ('        result = _combination_attribution_guard(result, claim, paper)\n'
       '        result = _context_attribution_guard(result, claim, paper)\n'
       '    return result')
if updated.count(old) != 1:
    raise SystemExit('Legacy-judge anchor changed; no changes made.')
updated = updated.replace(old, new, 1)

# Target disease is supplied for context validation without mutating the saved claim.
old = '        can_check_literature = not hype and graph["result"] not in ("supports", "contradicts")'
new = ('        claim_for_literature = {**claim, "_target_disease": '
       '(pack.get("disease") or {}).get("name", "")}\n'
       '        can_check_literature = not hype and graph["result"] not in ("supports", "contradicts")')
if updated.count(old) != 1:
    raise SystemExit('validate_claims anchor changed; no changes made.')
updated = updated.replace(old, new, 1)
for old,new in (
  ('lit = hypothesis_literature_check(claim, papers, judge, boundary, spotlight)',
   'lit = hypothesis_literature_check(claim_for_literature, papers, judge, boundary, spotlight)'),
  ('lit = literature_check(claim, papers, judge, boundary, spotlight)',
   'lit = literature_check(claim_for_literature, papers, judge, boundary, spotlight)'),
):
    if updated.count(old)!=1:
        raise SystemExit(f'Unexpected source at {old[:40]}; no changes made.')
    updated=updated.replace(old,new,1)

extra = Path(__file__).with_name('test_phase5_study_context.py')
if not extra.is_file():
    raise SystemExit('test_phase5_study_context.py missing; no changes made.')
compile(updated, str(verify), 'exec')
compile(extra.read_text(encoding='utf-8'), str(test), 'exec')
backup = verify.with_name('verify.py.before_context_fix.bak')
if backup.exists():
    raise SystemExit('Backup already exists; nothing changed.')
backup.write_bytes(verify.read_bytes())
verify.write_text(updated, encoding='utf-8', newline='\n')
test.write_text(extra.read_text(encoding='utf-8'), encoding='utf-8', newline='\n')
print('Applied study-context guard with backup:',backup)
print('Added', test)
print('Now run: python -m pytest tests/test_phase5_study_context.py -q')
