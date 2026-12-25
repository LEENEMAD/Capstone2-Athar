"""Apply ATHAR's narrowly scoped combination-attribution safeguard.

Run once from the ATHAR repo root:
    python apply_phase5_combo_fix.py

No pipeline outputs or audit data are changed. Source and regression-test backups
are created alongside the originals before editing them.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path


ROOT = Path.cwd()
VERIFY = ROOT / "src" / "phase5" / "verify.py"
TEST = ROOT / "tests" / "test_phase5_audit_regressions.py"
EXTRA_TEST = ROOT / "tests" / "test_phase5_combination_attribution.py"


def fail(message: str) -> None:
    raise SystemExit("Patch not applied: " + message)


for path in (VERIFY, TEST):
    if not path.is_file():
        fail(f"missing {path.relative_to(ROOT)}. Run from the ATHAR root directory.")

source = VERIFY.read_text(encoding="utf-8")
original_test = TEST.read_text(encoding="utf-8")
if "def _combination_attribution_guard(" in source:
    fail("verify.py already contains this safeguard; no files changed.")

# Marker code bundled with the patch (in the same directory as this script).
helper_path = Path(__file__).resolve().parent / "phase5_combo_guard.py"
if not helper_path.is_file():
    fail("phase5_combo_guard.py must be in the same folder as this script")
helper = helper_path.read_text(encoding="utf-8")

anchor_helper = "\ndef literature_check(claim: dict, papers: list[dict], judge: LLMClient | None,"
if source.count(anchor_helper) != 1:
    fail("could not uniquely locate literature_check() in verify.py")
source = source.replace(anchor_helper, "\n" + helper + "\n" + anchor_helper, 1)

# The experimental sentence judge also needs the same deterministic safeguard.
sentence_old = (
    '            return {"verdict": verdict, "pmid": pmid, "quote": sentence,\n'
    '                    "detail": str(reply.get("reason", ""))[:300],\n'
    '                    "method": "verified_source_sentence"}'
)
sentence_new = (
    '            result = {"verdict": verdict, "pmid": pmid, "quote": sentence,\n'
    '                      "detail": str(reply.get("reason", ""))[:300],\n'
    '                      "method": "verified_source_sentence"}\n'
    '            return _combination_attribution_guard(result, claim, paper)'
)
if source.count(sentence_old) != 1:
    fail("could not uniquely locate sentence-judge return; please review your local verify.py")
source = source.replace(sentence_old, sentence_new, 1)

legacy_old = (
    '    if claim.get("type") == "hypothesis" and verdict == "supports" and not reports_benefit(quote):\n'
    '        result.update(verdict="partially_supports",\n'
    '                      detail="judge said supports, but the quote reports no benefit in this disease "\n'
    '                             "(for example only safety or stable disease); downgraded")\n'
    '    return result'
)
legacy_new = (
    '    if claim.get("type") == "hypothesis" and verdict == "supports" and not reports_benefit(quote):\n'
    '        result.update(verdict="partially_supports",\n'
    '                      detail="judge said supports, but the quote reports no benefit in this disease "\n'
    '                             "(for example only safety or stable disease); downgraded")\n'
    '    if paper is not None:\n'
    '        result = _combination_attribution_guard(result, claim, paper)\n'
    '    return result'
)
if source.count(legacy_old) != 1:
    fail("could not uniquely locate final legacy judge return; local verify.py differs")
source = source.replace(legacy_old, legacy_new, 1)

# Previously expected failure must become a normal regression test.
xfail_pattern = re.compile(
    r"\n@pytest\.mark\.xfail\(\n\s+strict=True,\n\s+reason=\([\s\S]*?\n\s+\),\n\)\n(?=def test_combination_outcome_must_not_prove_monotherapy\()"
)
updated_test, count = xfail_pattern.subn("\n", original_test)
if count != 1:
    fail("could not uniquely locate the known-issue xfail decorator")

extra_path = Path(__file__).resolve().parent / "test_phase5_combination_attribution.py"
if not extra_path.is_file():
    fail("test_phase5_combination_attribution.py must be in the same folder as this script")
if EXTRA_TEST.exists():
    fail(f"{EXTRA_TEST.relative_to(ROOT)} already exists; no files changed")
extra_tests = extra_path.read_text(encoding="utf-8")

# Validate every source before writing any file.
for name, content in (
    (str(VERIFY), source), (str(TEST), updated_test), (str(EXTRA_TEST), extra_tests)
):
    compile(content, name, "exec")

for path, original, updated in (
    (VERIFY, VERIFY.read_bytes(), source),
    (TEST, TEST.read_bytes(), updated_test),
):
    backup = path.with_name(path.name + ".before_combo_fix.bak")
    if backup.exists():
        fail(f"backup already exists: {backup}; no files changed")

# Backup then save; filenames are explicit, and everything stays local.
VERIFY.with_name(VERIFY.name + ".before_combo_fix.bak").write_bytes(VERIFY.read_bytes())
TEST.with_name(TEST.name + ".before_combo_fix.bak").write_bytes(TEST.read_bytes())
VERIFY.write_text(source, encoding="utf-8", newline="\n")
TEST.write_text(updated_test, encoding="utf-8", newline="\n")
EXTRA_TEST.write_text(extra_tests, encoding="utf-8", newline="\n")

print("Applied combination-attribution safeguard to verify.py (legacy and sentence judge).")
print("Removed the expected-failure marker from the existing audit regression test.")
print("Added tests/test_phase5_combination_attribution.py.")
print("Created .before_combo_fix.bak backups next to modified files.")
print("Now run: python -m pytest tests/test_phase5.py tests/test_source_aware_guards.py tests/test_phase5_audit_regressions.py tests/test_phase5_combination_attribution.py -q")
