"""Apply ATHAR Step 48: only fully supported claims enter the written explanation.

Run once from ATHAR root: python apply_phase5_explanation_policy.py
Modifies only src/phase5/pipeline.py and adds tests/test_phase5_explanation_policy.py.
Does not modify generated Phase 5 results, audit data, or rankings.
"""
from __future__ import annotations

import ast
import shutil
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path.cwd()
TARGET = ROOT / 'src' / 'phase5' / 'pipeline.py'
TEST_SOURCE = Path(__file__).resolve().with_name('test_phase5_explanation_policy.py')
TEST_TARGET = ROOT / 'tests' / 'test_phase5_explanation_policy.py'

OLD_BLOCK = '''    good = [c for c in checked if c["status"] in (SUPPORTED, PARTIAL)]
    record["claims"] = checked
    record["flagged_claims"] = [c["id"] for c in checked if c not in good]
    record["explanation"] = " ".join(c["text"] for c in good) or None
'''
NEW_BLOCK = '''    # A partial finding may be useful for researchers, but must not be
    # published unchanged as if the full sentence passed validation.
    record["claims"] = checked
    record["flagged_claims"] = [c["id"] for c in checked if c["status"] != SUPPORTED]
    record["explanation"] = explanation_from_claims(checked)
    excluded = sum(c["status"] == PARTIAL for c in checked)
    if excluded:
        record["notes"].append(
            f"Excluded {excluded} partially supported claim(s) from the written explanation; "
            "they remain visible in claim validation."
        )
'''
INSERT_BEFORE = '''MAX_CLAIMS = 7
'''
HELPER = '''MAX_CLAIMS = 7


def explanation_from_claims(claims: list[dict]) -> str | None:
    """Return only claims that received full automated support.

    PARTIAL and UNSUPPORTED claims stay in the detailed claim record.
    'supported' remains an automated judgement, not clinical validation.
    """
    return " ".join(c["text"] for c in claims if c.get("status") == SUPPORTED) or None
'''
OLD_DOC = '''  language model -> validate every claim -> keep supported / partially supported
  claims as the explanation, flag the rest -> confidence indicator'''
NEW_DOC = '''  language model -> validate every claim -> put only supported claims in
  the explanation; retain partial/unsupported claims for review -> confidence'''


def main() -> None:
    if not TARGET.is_file():
        raise SystemExit(f"Could not find {TARGET}. Open CMD from ATHAR root.")
    if not TEST_SOURCE.is_file():
        raise SystemExit(f"Missing {TEST_SOURCE.name}; extract all package files together.")
    if TEST_TARGET.exists() and TEST_TARGET.read_bytes() != TEST_SOURCE.read_bytes():
        raise SystemExit(f'Safety stop: {TEST_TARGET} exists with different contents. No changes made.')
    original = TARGET.read_text(encoding='utf-8')
    if NEW_BLOCK in original and 'def explanation_from_claims' in original:
        print('Explanation policy already installed; no changes made to pipeline.py.')
    else:
        if original.count(OLD_BLOCK) != 1:
            raise SystemExit('Safety stop: expected original pipeline code not found exactly once. No changes made.')
        if original.count(INSERT_BEFORE) != 1 or 'def explanation_from_claims' in original:
            raise SystemExit('Safety stop: helper insertion location differs. No changes made.')
        patched = original.replace(OLD_BLOCK, NEW_BLOCK, 1)
        patched = patched.replace(INSERT_BEFORE, HELPER, 1)
        if OLD_DOC in patched:
            patched = patched.replace(OLD_DOC, NEW_DOC, 1)
        ast.parse(patched, filename=str(TARGET))
        timestamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        backups = ROOT / 'athar_patch_backups' / 'phase5_explanation_policy'
        backups.mkdir(parents=True, exist_ok=True)
        backup = backups / f'pipeline.py.{timestamp}.bak'
        n = 1
        while backup.exists():
            backup = backups / f'pipeline.py.{timestamp}.{n}.bak'
            n += 1
        shutil.copy2(TARGET, backup)
        TARGET.write_text(patched, encoding='utf-8')
        print(f'Patched: {TARGET.relative_to(ROOT)}')
        print(f'Backup: {backup.relative_to(ROOT)}')
    TEST_TARGET.parent.mkdir(exist_ok=True)
    if not TEST_TARGET.exists():
        shutil.copy2(TEST_SOURCE, TEST_TARGET)
        print(f'Added test: {TEST_TARGET.relative_to(ROOT)}')
    else:
        print('Test file already present; unchanged.')
    print('Existing experiments, audit files, and backend export were NOT modified.')


if __name__ == '__main__':
    main()
