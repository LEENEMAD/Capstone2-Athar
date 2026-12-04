"""ATHAR Phase 3: disease-grouped VALIDATION of a mechanism-aware graph signal.

Does NOT retrain a model, open the final test split, modify locked blend weights,
or overwrite Phase 3/4/5 outputs. Run: python -m src.models.evidence_validation

A newly designed, training-graph-only relevance signal is evaluated on all
candidate drugs, rather than on the already-ranked top 10. It is a hypothesis,
NOT a known improvement. Full pipeline needs installed project dependencies and
saved model checkpoints. This standalone module's math can be unit-tested alone.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np
import scipy.sparse as sp

# Score weights are design assumptions, *not* evidence of benefit, signs of
# efficacy, or fitted parameters. Generic/movement relationships are downweighted.
ACTIVE_RELATIONS = {
    "INHIBITOR", "BLOCKER", "ANTAGONIST", "INVERSE_AGONIST", "AGONIST",
    "ACTIVATOR", "PARTIAL_AGONIST", "NEGATIVE_ALLOSTERIC_MODULATOR",
    "POSITIVE_ALLOSTERIC_MODULATOR", "POSITIVE_MODULATOR", "OPENER",
}
WEAK_RELATIONS = {"TRANSPORTER", "ENZYME", "CARRIER", "SUBSTRATE"}
DEFAULT_WEIGHTS = (0.0, 0.02, 0.05, 0.10, 0.20, 0.30)


def _np(x):
    return np.asarray(x.detach().cpu().numpy() if hasattr(x, "detach") else x)


def relation_weight(name: str) -> float:
    """Molecular relation *specificity*, not clinical effectiveness."""
    suffix = name.split("::")[-1].upper()
    if suffix in ACTIVE_RELATIONS:
        return 1.0
    if suffix in WEAK_RELATIONS:
        return 0.05
    if suffix in {"TARGET", "BINDING_AGENT", "BINDER", "MODULATOR"}:
        return 0.40
    return 0.15


def _sparse_paths(graph, candidate_idxs, disease_idxs):
    """Construct (candidate x gene) and (unique disease x gene) matrices.

    Every included edge comes from the same model-training graph the locked
    model uses; no held-out label or Phase 4 exported path is loaded.
    """
    candidate_idxs = _np(candidate_idxs).astype(np.int64)
    disease_idxs = _np(disease_idxs).astype(np.int64)
    unique_diseases, disease_inverse = np.unique(disease_idxs, return_inverse=True)
    n = len(graph.entity_ids)
    gene_global = np.array([i for i, x in enumerate(graph.entity_ids)
                            if x.startswith("GENE::")], dtype=np.int64)
    gene_map = np.full(n, -1, dtype=np.int64)
    gene_map[gene_global] = np.arange(len(gene_global))
    drug_map = np.full(n, -1, dtype=np.int64)
    drug_map[candidate_idxs] = np.arange(len(candidate_idxs))
    disease_map = np.full(n, -1, dtype=np.int64)
    disease_map[unique_diseases] = np.arange(len(unique_diseases))

    triples = _np(graph.triples).astype(np.int64, copy=False)
    drug_rows, drug_cols, drug_values = [], [], []
    disease_rows, disease_cols = [], []

    for rid, relation in enumerate(graph.relations):
        if not (relation.startswith("DRUG_GENE::") or relation.startswith("DISEASE_GENE::")):
            continue
        edges = triples[triples[:, 1] == rid]
        if edges.size == 0:
            continue
        gene_cols = gene_map[edges[:, 2]]
        if relation.startswith("DRUG_GENE::"):
            rows = drug_map[edges[:, 0]]
            good = (rows >= 0) & (gene_cols >= 0)
            drug_rows.append(rows[good])
            drug_cols.append(gene_cols[good])
            drug_values.append(np.full(good.sum(), relation_weight(relation)))
        elif relation == "DISEASE_GENE::ASSOCIATED_WITH":
            rows = disease_map[edges[:, 0]]
            good = (rows >= 0) & (gene_cols >= 0)
            disease_rows.append(rows[good])
            disease_cols.append(gene_cols[good])

    d_r = np.concatenate(drug_rows) if drug_rows else np.array([], dtype=np.int64)
    d_c = np.concatenate(drug_cols) if drug_cols else np.array([], dtype=np.int64)
    d_v = np.concatenate(drug_values) if drug_values else np.array([], dtype=np.float64)
    q_r = np.concatenate(disease_rows) if disease_rows else np.array([], dtype=np.int64)
    q_c = np.concatenate(disease_cols) if disease_cols else np.array([], dtype=np.int64)

    drug = sp.coo_matrix((d_v, (d_r, d_c)),
                         shape=(len(candidate_idxs), len(gene_global))).tocsr()
    disease = sp.coo_matrix((np.ones(len(q_r)), (q_r, q_c)),
                            shape=(len(unique_diseases), len(gene_global))).tocsr()
    # Repeated raw triples must not increase evidence; at most weight 1 per pair.
    drug.data = np.clip(drug.data, 0, 1)
    disease.data[:] = 1.0
    disease.eliminate_zeros()
    return drug, disease, disease_inverse


def mechanism_overlap(graph, evaluation):
    """Return score matrix (validation queries x all eligible candidate drugs).

    Denominators use NUMBER of distinct genes (not weighted drug strength), so
    a sole transporter relation doesn't become equal to a sole inhibitor after
    normalization. Overlap does not establish clinical benefit or causality.
    """
    drug, disease, inverse = _sparse_paths(graph, evaluation.candidate_index,
                                            evaluation.query_disease_index)
    # For the denominator, count nonzero gene associations, irrespective of
    # relation weight. Avoid sqrt(0) for drugs/diseases without any gene path.
    drug_count = np.diff(drug.indptr).astype(float)
    disease_count = np.diff(disease.indptr).astype(float)
    denom = np.sqrt(np.maximum(disease_count[inverse], 1.0))[:, None] * \
            np.sqrt(np.maximum(drug_count, 1.0))[None, :]
    overlap = (disease[inverse] @ drug.T).toarray()
    signal = overlap / denom
    return signal


def standardise_rows(matrix):
    matrix = np.asarray(matrix, dtype=np.float64)
    return (matrix - matrix.mean(axis=1, keepdims=True)) / \
        (matrix.std(axis=1, keepdims=True) + 1e-9)


def metrics_from_ranks(ranks):
    ranks = np.asarray(ranks, dtype=np.float64)
    if ranks.size == 0 or np.any(~np.isfinite(ranks)) or np.any(ranks < 1):
        raise ValueError("Invalid filtered ranks")
    return {
        "queries": int(ranks.size),
        "MRR": float(np.mean(1.0 / ranks)),
        "Hits@1": float(np.mean(ranks <= 1)),
        "Hits@3": float(np.mean(ranks <= 3)),
        "Hits@10": float(np.mean(ranks <= 10)),
        "median_rank": float(np.median(ranks)),
    }


def disease_group_folds(disease_ids, n_folds=5, seed=42):
    disease_ids = np.asarray(disease_ids, dtype=str)
    unique = np.unique(disease_ids)
    if unique.size < n_folds:
        raise ValueError("Too few distinct diseases for grouped evaluation")
    shuffled = np.random.default_rng(seed).permutation(unique)
    return [np.isin(disease_ids, fold) for fold in np.array_split(shuffled, n_folds)]


def grouped_cv(ranks_per_weight, weights, disease_ids, n_folds=5, seed=42):
    """Select target weight away from every evaluation fold's diseases."""
    ranks = np.asarray(ranks_per_weight, dtype=float)
    weights = tuple(float(w) for w in weights)
    disease_ids = np.asarray(disease_ids, dtype=str)
    if ranks.shape != (len(weights), len(disease_ids)):
        raise ValueError("Rank-matrix dimensions don't match weights and queries")
    if not weights or weights[0] != 0:
        raise ValueError("First weight must be baseline 0")
    if np.any((ranks <= 0) | ~np.isfinite(ranks)):
        raise ValueError("Invalid ranks")
    oof = np.full(ranks.shape[1], np.nan)
    selected = np.full(ranks.shape[1], np.nan)
    folds = disease_group_folds(disease_ids, n_folds, seed)
    fold_rows = []
    for i, heldout in enumerate(folds, 1):
        train = ~heldout
        train_mrr = (1.0 / ranks[:, train]).mean(axis=1)
        best = int(np.argmax(train_mrr))  # Tie => first/smallest weight
        oof[heldout] = ranks[best, heldout]
        selected[heldout] = weights[best]
        fold_rows.append({"fold": i, "validation_queries": int(heldout.sum()),
                          "diseases": int(np.unique(disease_ids[heldout]).size),
                          "selected_weight": weights[best],
                          "baseline_MRR": float(np.mean(1.0 / ranks[0, heldout])),
                          "candidate_MRR": float(np.mean(1.0 / ranks[best, heldout]))})
    assert np.isfinite(oof).all()
    return oof, selected, fold_rows


def bootstrap_delta_ci(original_ranks, new_ranks, disease_ids, seed=44, draws=1000):
    """95% percentile CI for paired MRR delta, resampled BY DISEASE."""
    baseline = 1.0 / np.asarray(original_ranks, dtype=float)
    newer = 1.0 / np.asarray(new_ranks, dtype=float)
    diseases, inv = np.unique(np.asarray(disease_ids, dtype=str), return_inverse=True)
    sums = np.bincount(inv, weights=newer - baseline)
    counts = np.bincount(inv)
    rng = np.random.default_rng(seed)
    samples = rng.integers(0, len(diseases), size=(draws, len(diseases)))
    changes = sums[samples].sum(axis=1) / counts[samples].sum(axis=1)
    return [float(x) for x in np.quantile(changes, [0.025, 0.975])]


def check_train_graph_holdout_separation(graph, evaluation):
    """Fail if a validation drug-disease INDICATION is in training edges.

    This explicit edge check cannot detect indirect leakage from original raw
    graph source provenance or model-selection on this same validation split.
    """
    # ATHAR's frozen validation schema uses true_drug_* columns, not drug_id.
    # Compare the exact entity identifiers, avoiding assumptions about prefixes.
    required = {"true_drug_entity_id", "disease_entity_id"}
    if not required.issubset(evaluation.queries.columns):
        raise ValueError(f"Need {required} columns to certify no direct held-out edges; "
                         f"found {evaluation.queries.columns}")
    train = _np(graph.triples)
    targets = train[train[:, 1] == graph.target_relation_index]
    training_pairs = set(map(tuple, targets[:, (0, 2)].tolist()))
    queries = evaluation.queries.select("true_drug_entity_id", "disease_entity_id").iter_rows()
    unseen = []
    for drug_entity_id, disease_entity_id in queries:
        d = graph.entity_to_index.get(drug_entity_id)
        z = graph.entity_to_index.get(disease_entity_id)
        if d is None or z is None:
            raise ValueError("Cannot certify held-out separation: validation query "
                             f"entity missing from graph: {drug_entity_id}, {disease_entity_id}")
        if (d, z) in training_pairs:
            unseen.append((drug_entity_id, disease_entity_id))
    if unseen:
        raise ValueError(f"LEAKAGE: {len(unseen)} validation labels occur as training "
                         f"INDICATION edges. Examples: {unseen[:3]}")
    return {"checked_validation_queries": evaluation.queries.height,
            "direct_training_edge_overlap": 0}


def run(args):
    # Keep nonessential project imports inside run(), so pure functions and
    # unit tests can work without loading pretrained checkpoints or Polars.
    import polars as pl
    from src.models.blend import all_member_scores, blend
    from src.models.common import evaluate_scores, pick_device, read_json
    from src.models.graph_data import (DEFAULT_PROCESSED_DIR, DEFAULT_EXPERIMENT_DIR,
                                       load_graph, load_evaluation)

    if args.split != "validation":
        raise SystemExit("This experimental workflow is validation-only; test is prohibited.")
    exp_dir = Path(args.experiment_dir or DEFAULT_EXPERIMENT_DIR)
    processed = Path(args.processed_dir or DEFAULT_PROCESSED_DIR)
    config_file = exp_dir / "blends" / "final_blend.json"
    config = read_json(config_file)
    if config.get("variant") != "score_005":
        raise ValueError("Expected the locked score_005 graph variant")
    if "validation" not in config:
        raise ValueError("Locked blend is missing a validation baseline")
    if exp_dir.resolve() != Path(DEFAULT_EXPERIMENT_DIR).resolve():
        raise ValueError("ATHAR's blend loader resolves checkpoints in the default "
                         "experiments directory. Use the project's default path.")

    graph = load_graph(config["variant"], processed, verbose=True)
    evaluation = load_evaluation(graph, "validation", processed)
    leakage_check = check_train_graph_holdout_separation(graph, evaluation)
    device = pick_device(args.device)
    print("Scoring the original locked blend on validation (no retraining)...")
    members = all_member_scores(graph, evaluation, config, device)
    original = blend(members, config["weights"])
    print("Computing mechanism-weighted overlap from the training graph only...")
    signal = standardise_rows(mechanism_overlap(graph, evaluation))
    weights = tuple(float(w) for w in args.weights)
    if weights[0] != 0 or weights != tuple(sorted(set(weights))) or any(w < 0 for w in weights):
        raise ValueError("Weights must start with 0 and be sorted, unique, nonnegative")

    all_ranks = []
    print("Evaluating the FULL candidate universe with ATHAR's filtered-rank evaluator...")
    for w in weights:
        _, rows = evaluate_scores(original + w * signal, evaluation)
        ranks = np.asarray(pl.DataFrame(rows)["filtered_rank"], dtype=float)
        if len(ranks) != evaluation.queries.height:
            raise RuntimeError("Ranking evaluator returned a different query count")
        all_ranks.append(ranks)
        print(f"  additional evidence weight {w:.2f}: MRR {np.mean(1.0/ranks):.5f}")
    ranks = np.stack(all_ranks)
    disease_ids = evaluation.queries["disease_id"].to_numpy()
    oof, per_query_weight, folds = grouped_cv(ranks, weights, disease_ids,
                                               n_folds=args.folds, seed=args.seed)
    baseline = metrics_from_ranks(ranks[0])
    comparison = metrics_from_ranks(oof)
    ci = bootstrap_delta_ci(ranks[0], oof, disease_ids)
    best_in_sample = int(np.argmax(np.mean(1.0 / ranks, axis=1)))
    reported = config.get("validation", {})
    if abs(baseline["MRR"] - float(reported.get("MRR", baseline["MRR"]))) > 0.01:
        raise RuntimeError("Baseline MRR differs >0.01 from locked config: check "
                           "model checkpoints, processed data and evaluator versions. "
                           "No results written.")
    result = {
        "purpose": "EXPERIMENTAL: grouped validation of added mechanistic overlap; not a clinical metric",
        "split": "validation", "no_test_used": True,
        "method": "Original locked blend + w * standardized training-graph mechanism overlap",
        "weights_tested": list(weights), "disease_group_folds": args.folds,
        "fold_seed": args.seed, "leakage_check": leakage_check,
        "baseline_locked_validation_config": reported,
        "baseline_recomputed": baseline, "candidate_grouped_cv": comparison,
        "delta_MRR_cv_minus_baseline": comparison["MRR"] - baseline["MRR"],
        "paired_disease_bootstrap_delta_MRR_95CI": ci,
        "folds": folds,
        "all_validation_fit_best_weight_optimistic": weights[best_in_sample],
        "all_validation_fit_MRR_optimistic": metrics_from_ranks(ranks[best_in_sample])["MRR"],
        "limitations": [
            "Original blend weights were chosen on this same validation set; CV is not fully independent.",
            "Mechanistic overlap is a graph heuristic, not evidence of efficacy.",
            "Raw graph-source provenance and independent disease links were not externally audited.",
            "New weight cannot be called better without independent external/prospective evaluation.",
        ],
    }
    out = Path(args.output_dir or (exp_dir / "prioritization" / "validation_evidence_v1"))
    out.mkdir(parents=True, exist_ok=True)
    (out / "comparison.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    with (out / "validation_query_comparison.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["disease_id", "drug_id", "original_filtered_rank", "experimental_oof_filtered_rank",
                         "fold_selected_weight", "reciprocal_rank_change"])
        for d, drug_id, r0, r1, w in zip(
                disease_ids, evaluation.queries["true_drug_id"].to_list(),
                ranks[0], oof, per_query_weight):
            writer.writerow([d, drug_id, int(r0), int(r1), f"{w:.3f}", f"{1/r1 - 1/r0:.8f}"])
    report = f"""# ATHAR experimental mechanism-aware ranking evaluation

This run uses **validation only** and does not update any model or website results.

- Validation queries: {len(disease_ids):,}
- Number of held-out-by-disease folds: {args.folds}
- Original locked blend: MRR **{baseline['MRR']:.5f}**, Hits@10 **{baseline['Hits@10']:.3f}**
- Experimental OOF result: MRR **{comparison['MRR']:.5f}**, Hits@10 **{comparison['Hits@10']:.3f}**
- Paired delta MRR: **{comparison['MRR'] - baseline['MRR']:+.5f}**
- Paired disease-resampling 95% interval: **[{ci[0]:+.5f}, {ci[1]:+.5f}]**
- All-validation best extra weight (optimistic): **{weights[best_in_sample]}**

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
"""
    (out / "REPORT.md").write_text(report, encoding="utf-8")
    print("\nORIGINAL LOCKED BLEND:", baseline)
    print("GROUPED VALIDATION EXPERIMENT:", comparison)
    print(f"Delta MRR {comparison['MRR']-baseline['MRR']:+.5f}, 95% paired CI {ci}")
    print("CSV:", out / "validation_query_comparison.csv")
    print("REPORT:", out / "REPORT.md")
    print("No models retrained; test data unused; existing exports unchanged.")
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--split", default="validation", choices=["validation"],
                   help="Only validation; testing is deliberately disabled")
    p.add_argument("--processed-dir")
    p.add_argument("--experiment-dir")
    p.add_argument("--device", default="cpu", help="'cpu' is the safest Windows default")
    p.add_argument("--folds", type=int, default=5)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--weights", nargs="+", type=float, default=DEFAULT_WEIGHTS)
    p.add_argument("--output-dir", help="Output directory for results only")
    return run(p.parse_args(argv))


if __name__ == "__main__":
    main()
