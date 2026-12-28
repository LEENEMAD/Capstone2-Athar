ATHAR — Experimental Evidence-Aware Research Prioritization (Step 53)
===================================================================

WHY
Adds a second, transparent ranking for RESEARCH TRIAGE only.
The locked Phase 3 R-GCN + DistMult + similar-diseases model is not modified.
Phase 4 evidence is used to reprioritize the ALREADY GENERATED top-10 per disease.

INSTALL (from ATHAR project root, Windows CMD)
1. Back up or commit your own changes as appropriate.
2. Extract this ZIP INTO THE PROJECT ROOT, preserving the src/models and tests paths.
   It adds two new Python files; no existing source files are overwritten.
3. From ATHAR project root:
   python -m pytest tests\test_evidence_rerank.py -q
   python -m src.models.evidence_rerank

OUTPUT (new directory; existing exports unchanged)
experiments\prioritization\evidence_priority_v1\candidate_priority.csv
experiments\prioritization\evidence_priority_v1\summary.json
experiments\prioritization\evidence_priority_v1\REPORT.md

Example alternate sensitivity run (new directory):
python -m src.models.evidence_rerank --evidence-weight 0.15 --output experiments\prioritization\evidence_weight015

HOW IT WORKS
- Reads ATHAR-web/backend/data/athar_explanations.json
- Keeps original rank and original score for all 1,000 candidates
- Normalizes model scores within a disease's available top-k list
- Separately scores the top two DISTINCT graph-linked genes
- Drug action edges (agonist/antagonist/inhibitor) given more research relevance
  than generic target edges, with very little weight for transporters/enzymes
- Does not reward dozens of redundant gene paths, and flags duplicate formulations
- Combines model (70%) with graph signal (30%) as a TUNABLE HEURISTIC
- Does NOT use Phase 5/LLM support to avoid circular evaluation

BE CAREFUL
- New priority rank is not a validated ML prediction, efficacy probability,
  prescription, confirmed novelty, or improved clinical accuracy.
- Disease-gene scores measure graph association, not causal drug effect.
- New ranking can only reorder the precomputed top-10 and may miss all other drugs.
- Full improvement claims require independent VALIDATION ONLY evaluation with
  training-only evidence, avoiding held-out indication leakage.
- Do NOT overwrite final_blend.json, test metrics, top-k rankings or web exports.
