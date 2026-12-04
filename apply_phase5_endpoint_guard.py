"""Apply ATHAR Step 50 endpoint/quote safeguard; no output data is overwritten.

Run from ATHAR root: python apply_phase5_endpoint_guard.py
"""
from __future__ import annotations

import ast
import shutil
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path.cwd()
SOURCE = ROOT / 'src/phase5/verify.py'
NEW_TEST = ROOT / 'tests/test_phase5_endpoint_guard.py'
HELPER = Path(__file__).resolve().with_name('phase5_endpoint_guard.py')
TEST_TEMPLATE = Path(__file__).resolve().with_name('test_phase5_endpoint_guard.py')

if not all(p.is_file() for p in (SOURCE, HELPER, TEST_TEMPLATE)):
    raise SystemExit('Missing source or patch files. Run from ATHAR root and extract the full package.')
original = SOURCE.read_text(encoding='utf-8')
if 'def _endpoint_attribution_guard(' in original:
    raise SystemExit('Endpoint safeguard already installed; nothing changed.')
if '_combination_attribution_guard' not in original or '_context_attribution_guard' not in original:
    raise SystemExit('Missing prerequisite combination/context guards; no changes made.')
if NEW_TEST.exists() and NEW_TEST.read_bytes() != TEST_TEMPLATE.read_bytes():
    raise SystemExit('Different endpoint test already exists; nothing changed.')

anchor = '\ndef literature_check(claim: dict, papers: list[dict], judge: LLMClient | None,'
if original.count(anchor) != 1:
    raise SystemExit('literature_check anchor differs; no changes made.')
patched = original.replace(anchor, '\n' + HELPER.read_text(encoding='utf-8') + '\n' + anchor, 1)

old_sentence = '            return _context_attribution_guard(result, claim, paper)'
new_sentence = ('            result = _context_attribution_guard(result, claim, paper)\n'
                '            return _endpoint_attribution_guard(result, claim, paper)')
if patched.count(old_sentence) != 1:
    raise SystemExit('Sentence judge source differs; no changes made.')
patched = patched.replace(old_sentence, new_sentence, 1)

old_legacy = '        result = _context_attribution_guard(result, claim, paper)\n    return result'
new_legacy = ('        result = _context_attribution_guard(result, claim, paper)\n'
              '        result = _endpoint_attribution_guard(result, claim, paper)\n'
              '    return result')
if patched.count(old_legacy) != 1:
    raise SystemExit('Legacy judge source differs; no changes made.')
patched = patched.replace(old_legacy, new_legacy, 1)

ast.parse(patched, filename=str(SOURCE))
ast.parse(TEST_TEMPLATE.read_text(encoding='utf-8'), filename=str(TEST_TEMPLATE))
backup_dir = ROOT / 'athar_patch_backups' / 'phase5_endpoint_guard'
backup_dir.mkdir(parents=True, exist_ok=True)
timestamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
backup = backup_dir / f'verify.py.{timestamp}.bak'
if backup.exists():
    raise SystemExit('Backup name collision; nothing changed.')
shutil.copy2(SOURCE, backup)
SOURCE.write_text(patched, encoding='utf-8')
NEW_TEST.parent.mkdir(parents=True, exist_ok=True)
if not NEW_TEST.exists():
    shutil.copy2(TEST_TEMPLATE, NEW_TEST)
print('Patched src/phase5/verify.py')
print('Backup:', backup)
print('New tests:', NEW_TEST)
print('Original audit, saved explanations and rankings unchanged.')
