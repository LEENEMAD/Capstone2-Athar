ATHAR Step 48 — Explanation Publication Policy

Purpose:
- Written Phase 5 prose includes only automatically SUPPORTED claims.
- PARTIALLY_SUPPORTED and UNSUPPORTED claims remain visible in the claims list.
- PARTIAL claims are flagged as excluded, and the record gets a note.
- No changes to the science judge, confidence calculation, graph ranking, or audit.

Instructions from C:\Users\Admin\Desktop\ATHAR> in CMD:
1. Extract ALL of these files into your ATHAR root folder:
   apply_phase5_explanation_policy.py
   test_phase5_explanation_policy.py
   preview_phase5_explanation_policy.py
   README.txt

2. Run:
   python apply_phase5_explanation_policy.py

3. Regression tests:
   set ATHAR_SENTENCE_JUDGE=0
   python -m pytest tests\test_phase5.py tests\test_source_aware_guards.py tests\test_phase5_audit_regressions.py tests\test_phase5_combination_attribution.py tests\test_phase5_study_context.py tests\test_phase5_explanation_policy.py -q

   Expected new tests: 6 passing cases. If your prior 53 continue passing:
   59 passed.

4. Preview how the saved 500 Phase 5 records would be affected (READ-ONLY):
   python preview_phase5_explanation_policy.py

Do not replace existing saved outputs yet.
The website currently reads ATHAR-web\backend\data\athar_phase5.json, not pipeline.py.
Until saved results are separately updated and verified, its existing explanations
will not change. This patch only changes FUTURE Phase 5 output generation.

This does NOT prove the remaining auto-supported claims are true or establish
an improved 23.3% false-acceptance metric. Human audit/re-evaluation is needed.

The installer refuses to overwrite unexpected versions of pipeline.py and
creates a timestamped backup in athar_patch_backups/phase5_explanation_policy/.
