# ATHAR — Consolidated stabilization and release audit

## This patch does

1. **Batch resilience:** Phase 5 continues after a per-candidate Ollama/PubMed error; saves a retryable failure record under `experiments/phase5/failures/` instead of aborting the entire run. Already-completed candidate records remain untouched unless `--overwrite` succeeds.
2. **Safe checkpoints:** Candidate JSON is written atomically; the combined `athar_phase5.json` and run manifest are checkpointed every 10 attempted candidates and again on clean exit/interrupt.
3. **Timeout handling:** A provider timeout is classified as `LLMTimeoutError`, preventing a second full 600-second wait in `generate_claims`. Set `OLLAMA_TIMEOUT_SECONDS` to tune the timeout; the default is unchanged at 600 seconds.
4. **Full dataset release audit:** A read-only script checks Phase 4 disease/rank coverage, Phase 5 candidate coverage, claim status and citations, supported-only **website** explanations, website/source data consistency, and writes a JSON/Markdown report.
5. **Regression tests:** Seven new tests for batch resilience, timeouts, and release checks (combined with 48 existing focused tests: 55 passed locally).

## Before applying

- Close the Python Phase 5 process if it is running. The backend and frontend do not need a code change in this patch.
- The original research data, model checkpoints, website files, trained rankings, and prior Phase 5 validation results are **not modified** by installation.
- Installation checks SHA-256 hashes of the exact source files from your uploaded ZIP and refuses to overwrite files changed since then.

## Install in Windows CMD

Save `ATHAR_finish_patch.zip` inside `C:\Users\Admin\Desktop\ATHAR`, then from there:

```cmd
powershell -NoProfile -Command "Expand-Archive -LiteralPath .\ATHAR_finish_patch.zip -DestinationPath .\ATHAR_finish_patch -Force"
python ATHAR_finish_patch\apply_patch.py
python ATHAR_finish_patch\apply_patch.py --apply
python -m pytest tests\test_phase5_batch_reliability.py tests\test_athar_release_check.py tests\test_phase5_disease_acronyms.py tests\test_phase5_study_context.py tests\test_source_aware_guards.py tests\test_phase5_combination_attribution.py tests\test_phase5_endpoint_guard.py tests\test_phase5_explanation_policy.py tests\test_phase5_audit_regressions.py -q
python tools\athar_release_check.py
```

**If a safety hash check fails, STOP:** do not manually replace files. The uploaded source differs from the current local files and must be reconciled.

## Reading the report

Open `experiments\release_audit\athar_release_audit.md`.

- `phase4_candidates` / `diseases`: structural coverage of Phase 4 results.
- `phase5_completed` / `phase5_coverage_percent`: how much of Phase 5 is actually finished; do not present 500 records as 1,000.
- `ERROR`: internal inconsistencies that need attention before release.
- `WARNING`: incomplete coverage, missing files, or limitations requiring disclosure.
- Release checks are **not** proof of model accuracy, clinical efficacy, or claim-level scientific correctness.

## Run remaining Phase 5 candidates (optional, resource intensive)

From ATHAR root, with your normal `.venv`, NCBI email and Ollama configured:

```cmd
set "ATHAR_LLM_PROVIDER=ollama"
set "ATHAR_LLM_MODEL=qwen2.5:7b"
python -m src.phase5.run --all --checkpoint-every 10
```

This skips completed candidates and processes **only unfinished** candidates. On timeout, the batch continues and records a retryable failure. Run the same command again to retry unfinished entries; previously finished candidates are skipped. To limit a single batch to 25 newly completed records use `--max-new 25`, but a complete 1,000-candidate Phase 5 run can be time-consuming on CPU hardware.

Use `--offline` ONLY when the required queries are already cached. An offline cache miss is recorded as unfinished, not as scientific failure.

Do not run `--overwrite` on your 500 existing Phase 5 results unless you deliberately plan a new versioned experiment: this would replace them on successful reprocessing. If you need to rerun research, copy the `experiments/phase5/` folder to a backup first and document the model and prompt versions.

## Release scope & caveats

- The ZIP uploaded for review contained **code, not data or model checkpoints**, so the static source audit cannot verify your actual 100 diseases, 1,000 predictions, 500 Phase 5 records, or Phase 3 numerical performance until `athar_release_check.py` runs on your full local ATHAR checkout.
- The existing Phase 3/4 locked model and React/FastAPI website source code are preserved.
- The API reads saved predictions, not an online real-time inference service. The report and capstone presentation should say this.
- The earlier Dasatinib 7B verdict is evidence for a **preclinical** finding involving a combination with glucocorticoids. It is not evidence of clinical effectiveness in patients. Passing unit tests or automatic claim validation is not a clinical endorsement.
- The audit counts are descriptive. It does not replace independent held-out evaluation or manual claim-label audit. In previous audits, false acceptances were present and must be reported as a limitation.

