# ATHAR experimental mechanism-aware ranking evaluation

This run uses **validation only** and does not update any model or website results.

- Validation queries: 1,960
- Number of held-out-by-disease folds: 5
- Original locked blend: MRR **0.24091**, Hits@10 **0.392**
- Experimental OOF result: MRR **0.24469**, Hits@10 **0.402**
- Paired delta MRR: **+0.00378**
- Paired disease-resampling 95% interval: **[-0.00049, +0.00807]**
- All-validation best extra weight (optimistic): **0.02**

## Interpreting this result

The new signal prioritizes molecular mechanism labels over generic target,
transport, metabolism and carrier relationships. It only uses edges available
in ATHAR's **training graph**. It does not claim a treatment works, or that
all graph associations are experimentally verified.

**CRITICAL:** The original blend was selected on full validation. This run is
cross-validated only for the **new evidence weight**, not the entire model.
Do not claim an independent test improvement or tune against previous test results.

The `comparison.json` and query-level CSV contain the exact metrics. Leave
original models, explanations and website exports unchanged until an independent
validation and scientific review supports release.
