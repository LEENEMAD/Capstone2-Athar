"""
ATHAR Phase 3 - Score ensemble of trained models (validation only).

Blends the per-query scores of several trained runs (each standardised
per query, since models score on different scales), plus an optional
popularity term, and searches the mixing weights on validation.

Weights chosen and scored on the same queries would flatter the result,
so the honest estimate is 2-fold cross-validation over validation
diseases: weights are picked on one half of the diseases and scored on
the other, then the halves swap. The test set is never read.

    python -m src.models.ensemble --runs <rgcn-run> <distmult-run> [<complex-run>]

A member written as runA+runB+runC is the average of those runs'
standardised scores, e.g. the three seeds of one model.
"""

import argparse
import itertools

import numpy as np
import polars as pl

from src.models.common import (
    evaluate_scores,
    full_message_graph,
    load_trained_model,
    pick_device,
    read_json,
    resolve_run_dir,
    score_queries,
    write_json,
)
from src.models.graph_data import (
    DEFAULT_EXPERIMENT_DIR,
    DEFAULT_PROCESSED_DIR,
    load_evaluation,
    load_graph,
    training_positive_counts,
)

WEIGHT_STEPS = [round(w, 2) for w in np.arange(0.0, 1.01, 0.1)]
POPULARITY_WEIGHTS = [0.0, 0.05, 0.1, 0.2]
FOLD_SEED = 0


def standardise(scores):
    """Z-score each query's row so models on different scales can be mixed."""
    mean = scores.mean(axis=1, keepdims=True)
    std = scores.std(axis=1, keepdims=True) + 1e-9
    return (scores - mean) / std


def query_ranks(scores, evaluation):
    _, rows = evaluate_scores(scores, evaluation)
    return np.asarray(pl.DataFrame(rows)["filtered_rank"], dtype=float)


def metrics_from_ranks(ranks):
    return {
        "queries": int(ranks.size),
        "MRR": float(np.mean(1.0 / ranks)),
        "Hits@1": float(np.mean(ranks <= 1)),
        "Hits@3": float(np.mean(ranks <= 3)),
        "Hits@10": float(np.mean(ranks <= 10)),
        "MeanRank": float(np.mean(ranks)),
        "MedianRank": float(np.median(ranks)),
    }


def weight_grid(num_models):
    """Model weights on a 0.1 grid that sum to 1, times popularity weights."""
    for model_weights in itertools.product(WEIGHT_STEPS, repeat=num_models):
        if abs(sum(model_weights) - 1.0) > 1e-6:
            continue
        for popularity in POPULARITY_WEIGHTS:
            yield model_weights, popularity


def main(argv=None):

    parser = argparse.ArgumentParser(description="ATHAR score ensemble (validation)")
    parser.add_argument("--runs", nargs="+", required=True)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--processed-dir", default=str(DEFAULT_PROCESSED_DIR))
    parser.add_argument("--experiment-dir", default=str(DEFAULT_EXPERIMENT_DIR))
    args = parser.parse_args(argv)

    device = pick_device(args.device)
    members = [
        [resolve_run_dir(run, args.experiment_dir) for run in member.split("+")]
        for member in args.runs
    ]
    variants = {
        read_json(d / "config.json")["variant"] for member in members for d in member
    }

    if len(variants) != 1:
        raise SystemExit(f"All runs must use the same graph variant, got {sorted(variants)}.")

    graph = load_graph(variants.pop(), args.processed_dir, verbose=False)
    validation = load_evaluation(graph, "validation", args.processed_dir)

    print("ATHAR - Score ensemble (validation only)")
    print("----------------------------------------")

    # Score validation once per run; a member averages its runs.
    names, blocks = [], []

    for member in members:
        member_scores = []

        for run_dir in member:
            model, config = load_trained_model(run_dir, graph, device)
            scores = score_queries(
                model, graph, validation, device, full_message_graph(model, graph, device)
            )
            ranks = query_ranks(scores, validation)
            member_scores.append(standardise(scores))
            print(f"{config['model']:<9} alone: MRR {np.mean(1.0 / ranks):.4f}  ({run_dir.name})")

        names.append("+".join(d.name for d in member))
        blocks.append(standardise(sum(member_scores)))

    popularity = np.log1p(
        training_positive_counts(graph, validation.candidate_index).astype(float)
    )
    popularity = standardise(np.broadcast_to(popularity, blocks[0].shape))

    # Per-query ranks for every weight combination.
    print("\nSearching weights ...")
    combos, all_ranks = [], []

    for model_weights, pop_weight in weight_grid(len(blocks)):
        blended = sum(w * b for w, b in zip(model_weights, blocks)) + pop_weight * popularity
        combos.append((model_weights, pop_weight))
        all_ranks.append(query_ranks(blended, validation))

    all_ranks = np.stack(all_ranks)                 # (combos, queries)
    reciprocal = 1.0 / all_ranks

    # 2-fold cross-validation over diseases.
    diseases = validation.queries["disease_id"].to_numpy()
    unique = np.unique(diseases)
    rng = np.random.default_rng(FOLD_SEED)
    fold_a = set(rng.permutation(unique)[: len(unique) // 2])
    in_a = np.array([d in fold_a for d in diseases])

    cv_ranks = np.empty(diseases.size)
    picks = []

    for choose, score in [(in_a, ~in_a), (~in_a, in_a)]:
        best = int(np.argmax(reciprocal[:, choose].mean(axis=1)))
        picks.append(combos[best])
        cv_ranks[score] = all_ranks[best, score]

    # Final weights from all of validation (for use later), scored on the
    # same queries, so this number is optimistic by construction.
    best = int(np.argmax(reciprocal.mean(axis=1)))
    best_weights, best_pop = combos[best]

    single = [
        all_ranks[combos.index((tuple(1.0 if j == i else 0.0 for j in range(len(blocks))), 0.0))]
        for i in range(len(blocks))
    ]

    cv = metrics_from_ranks(cv_ranks)
    fitted = metrics_from_ranks(all_ranks[best])

    # 95% bootstrap interval of the cross-validated MRR (resampling queries).
    boot = np.random.default_rng(FOLD_SEED).integers(0, cv_ranks.size, (2000, cv_ranks.size))
    boot_mrr = (1.0 / cv_ranks[boot]).mean(axis=1)
    cv["MRR_95CI"] = [float(np.percentile(boot_mrr, 2.5)), float(np.percentile(boot_mrr, 97.5))]

    print("\nRESULT (validation)")
    print("-------------------")
    for name, ranks in zip(names, single):
        print(f"{name:<48} MRR {np.mean(1.0 / ranks):.4f}")
    print(f"{'ensemble, cross-validated (honest)':<48} MRR {cv['MRR']:.4f}  "
          f"Hits@1 {cv['Hits@1']:.4f}  Hits@10 {cv['Hits@10']:.4f}  median {cv['MedianRank']:.1f}  "
          f"95% CI {cv['MRR_95CI'][0]:.4f}-{cv['MRR_95CI'][1]:.4f}")
    print(f"{'ensemble, weights fitted on all validation':<48} MRR {fitted['MRR']:.4f}  (optimistic)")
    print(f"\nWeights picked per fold: {picks}")
    print(f"Final weights: models {dict(zip(names, best_weights))}, popularity {best_pop}")

    output = {
        "runs": names,
        "single_model_MRR": {n: float(np.mean(1.0 / r)) for n, r in zip(names, single)},
        "cross_validated": cv,
        "fitted_on_all_validation": fitted,
        "fold_picks": [{"model_weights": list(w), "popularity": p} for w, p in picks],
        "final_weights": {"model_weights": dict(zip(names, best_weights)), "popularity": best_pop},
        "fold_seed": FOLD_SEED,
    }

    output_dir = members[0][0].parent.parent / "ensembles"
    output_dir.mkdir(exist_ok=True)
    label = "__".join(
        member[0].name if len(member) == 1 else f"{member[0].name}_x{len(member)}"
        for member in members
    )
    output_path = output_dir / f"ensemble_{label}.json"
    write_json(output_path, output)
    print(f"\nSaved: {output_path}")


if __name__ == "__main__":
    main()
