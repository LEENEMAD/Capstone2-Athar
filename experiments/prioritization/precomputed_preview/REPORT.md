# ATHAR experimental candidate prioritization

Input: 1000 candidates from 100 diseases.

Evidence weight: 0.30; original model weight: 0.70.

Candidates that moved: 400. Diseases with a changed #1 candidate: 7.

## What this is
An explainable, **experimental research-triage ranking** of already-ranked candidates. The original prediction rank and score are preserved in the CSV.

## What this is not
It is **not** an improvement in predictive MRR, drug discovery accuracy, safety, novelty, or demonstrated clinical effectiveness. There is no independent ground-truth evaluation in these precomputed top-k results.

## Heuristic
For each disease, normalize original scores among the available candidates; compute a bounded graph signal from the two best **distinct** disease-linked genes, with stronger weight for recorded drug actions and minimal weight for metabolism/transport edges. Apply a small penalty to flagged possible duplicate forms; combine signals.

## Next real AI validation
Generate validation-split rankings for **all candidate drugs**, compute equivalent graph features strictly from training-only edges, and use disease-grouped cross-validation. Compare MRR, Hits@10 and candidate relevance against the unchanged locked baseline. Avoid using previously held-out indications to derive graph features or filters. The locked test set should remain sealed.
