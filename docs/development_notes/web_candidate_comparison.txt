ATHAR FEATURE: Candidate Drug Comparison (a real user-facing enhancement)

What this adds:
- Compare 2-3 candidates side by side on a disease Results page.
- Review model rank/score, warnings, disease tier, graph paths,
  Phase 5 availability, automated claim counts, literature assessment.
- Discover graph genes shared across compared candidates.
- Links to existing candidate detail pages.
- No new dependencies, API endpoints, background work, or model changes.

INSTALL (from C:\Users\Admin\Desktop\ATHAR):
1. Extract all files from ATHAR_candidate_comparison_feature.zip into the ATHAR root.
2. Run: python apply_candidate_comparison.py
3. Run: cd ATHAR-web\frontend
4. Run: npm run build
5. Run the normal frontend app and open any disease Results page.
6. Select two or three candidates, click Compare selected drugs.

Safety:
- The installer validates an exact insertion point in App.jsx, backs up
  the original under ATHAR-backups, and stops if the file changed unexpectedly.
- Existing local uncommitted edits are retained.
- No server-side/AI/generated results are modified.
- Scientific confidence and claims are clearly labelled automated.
- A full Vite build needs to run on your local project (JSX syntax was
  independently checked in the preparation environment).
