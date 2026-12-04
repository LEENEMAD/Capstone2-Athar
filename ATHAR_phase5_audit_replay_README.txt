ATHAR Phase 5 audit-aligned evaluation package
==============================================

PURPOSE
Read-only replay of deterministic post-judgment safeguards against the
original 60 labelled and previously-accepted audit claims.

CONTENTS
- athar_audit_replay.py                 (standalone runner)
- ATHAR_phase5_audit_replay_report.md   (method, metrics, limitations)
- audit_replay_rows.csv                 (actual 60-row output from supplied snapshot)
- audit_replay_summary.json             (metrics + SHA-256 input hashes)

DO NOT use this as the measured post-fix false-acceptance rate.
The run uses SAVED original LLM judgments and quotes, not a fresh Ollama run.

WINDOWS CMD
1. Put athar_audit_replay.py in the main ATHAR folder alongside src.
2. Keep the labelled audit file in audit_review\audit_sample.csv (or supply its path).
3. Open CMD in ATHAR root and run:
   python athar_audit_replay.py --audit audit_review\audit_sample.csv
4. Inspect audit_replay_output\audit_replay_summary.json and
   audit_replay_output\audit_replay_rows.csv.

The script imports the current local src.phase5.evidence, guards and verify.
It reads ATHAR-web\backend\data JSONs by default.
No generated explanations, models, audit labels or source files are modified.

The uploaded ZIP alone does not contain every original full PubMed abstract,
and the offline replay does not test changed LLM prompts. Full validation
requires actual retrieved source records and a live local LLM judge.
