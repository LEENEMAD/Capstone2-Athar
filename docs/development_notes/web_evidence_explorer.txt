ATHAR FEATURE 2: Interactive Knowledge Graph Explorer

Purpose
- Add an evidence graph to each candidate detail page.
- Visualize drug -> shared gene -> disease paths from the existing backend.
- Search gene symbols, names or identifiers; filter by recorded relation / evidence score.
- Highlight a gene and inspect its graph evidence, source types and recorded mechanism.
- Work with all 1,000 Phase 4 candidates, including the 500 without Phase 5 output.
- Use existing backend API: no additional dependencies, model executions or endpoints.

INSTALL (Windows CMD, from C:\Users\Admin\Desktop\ATHAR)
1. Extract the 4 ZIP contents directly into ATHAR root.
2. python apply_evidence_explorer.py
3. cd ATHAR-web\frontend
4. npm run build
5. Start the app normally; log in and open any candidate details page.
6. Use gene filters and gene-selection buttons under Knowledge Graph explorer.

Expected: Explorer appears between the Phase 5 section and the existing Shared genes list.
The existing detailed Shared genes list is intentionally retained for complete inspection.

Safety: installer creates a timestamped App.jsx backup, preserves existing CandidateCompare
and other changes, and stops if expected anchors are missing. Existing data, JSON,
prediction model, tests, and audit files are untouched.

Scientific limitation: this is visualization of graph records, NOT proof of clinical
benefit, biological causality or therapeutic safety. A high graph evidence score
is not a treatment-success probability.

If your local frontend build fails, copy and share the exact npm output.
