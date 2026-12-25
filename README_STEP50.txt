ATHAR — Step 50: endpoint-to-quote validation

Files:
- apply_phase5_endpoint_guard.py (one-time installer)
- phase5_endpoint_guard.py (guard source included in verify.py by installer)
- test_phase5_endpoint_guard.py (10 new deterministic regression tests)
- athar_audit_replay_v3.py (optional read-only audit replay)

Run from the ATHAR root in Windows CMD after extracting these files:
  python apply_phase5_endpoint_guard.py
  set ATHAR_SENTENCE_JUDGE=0
  python -m pytest tests\test_phase5.py tests\test_source_aware_guards.py tests\test_phase5_audit_regressions.py tests\test_phase5_combination_attribution.py tests\test_phase5_study_context.py tests\test_phase5_explanation_policy.py tests\test_phase5_endpoint_guard.py -q

Expected test count if the previous 59 tests are unchanged: 69 passed.

Optional offline diagnostic replay (reads original audit + original exported results):
  python athar_audit_replay_v3.py --audit audit_review\audit_sample.csv

A local dry run using the uploaded source snapshots produced:
  Original audit: 60 originally accepted, 14 labelled incorrect, 46 correct
  Offline replay: 6 labelled-incorrect downgraded, 9 labelled-correct downgraded
  Still supported in replay: 8 of 14 labelled-incorrect claims

This is NOT a fresh Phase 5 run or a measured post-fix acceptance rate. It
reuses old LLM responses and selected quotations. It does not verify all
abstracts or adjudicate provisional labels; it may wrongly reject valid cases.

The endpoint guard only checks whether a quoted passage names the endpoint
specified in a firm result claim (e.g., PFS, OS, ORR). It cannot prove that
results were statistically significant or caused by the named drug, and does
not address the five graph-only gene-disease audit disputes. We intentionally
avoid an arbitrary graph evidence-score threshold.

The installer creates a timestamped backup and modifies only verify.py and
adds a test file. Phase 4/5 saved JSON, rankings, audit labels and other source
files are left untouched. Your website will continue to display the old saved
explanations until they're explicitly regenerated or migrated.
