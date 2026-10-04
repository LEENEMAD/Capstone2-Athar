"""
ATHAR Phase 3 - Candidate Ranking.

Ranks every approved, non-withdrawn candidate drug for one disease with
a trained model. By default drugs already known to treat the disease
(any clean INDICATION, including held-out ones) are dropped so only
repurposing candidates remain. This CSV is the hand-off to Phase 4.

    python -m src.models.rank_candidates --run <run-name> --disease "asthma"
    python -m src.models.rank_candidates --run <run-name> --disease MONDO:0004979 --top-k 50
"""

import argparse
import re

import polars as pl
import torch

from src.models.common import (
    full_message_graph,
    load_trained_model,
    pick_device,
    read_json,
    resolve_run_dir,
)
from src.models.graph_data import (
    DEFAULT_EXPERIMENT_DIR,
    DEFAULT_PROCESSED_DIR,
    load_evaluation,
    load_graph,
    training_positive_counts,
)


def find_disease(query, processed_dir):
    """Match a disease by exact id, or by case-insensitive name substring."""

    diseases = (
        pl.read_parquet(
            f"{processed_dir}/indications.parquet",
            columns=["disease_id", "disease_name"],
        )
        .unique()
        .sort("disease_id")
    )

    exact = diseases.filter(pl.col("disease_id") == query)

    if exact.height:
        return exact.row(0, named=True)

    matches = diseases.filter(
        pl.col("disease_name").str.to_lowercase().str.contains(
            re.escape(query.lower())
        )
    )

    if matches.height == 0:
        raise SystemExit(f"No target disease matches {query!r}.")

    if matches.height > 1:
        exact_name = matches.filter(pl.col("disease_name").str.to_lowercase() == query.lower())

        if exact_name.height == 1:
            return exact_name.row(0, named=True)

        print(f"{matches.height} diseases match {query!r}; pass one of these ids:\n")
        print(matches.head(25))
        raise SystemExit(1)

    return matches.row(0, named=True)


@torch.no_grad()
def main(argv=None):

    parser = argparse.ArgumentParser(description="Rank candidate drugs for a disease")
    parser.add_argument("--run", required=True, help="Run name or run folder.")
    parser.add_argument("--disease", required=True, help="Disease id or name.")
    parser.add_argument("--top-k", type=int, default=25)
    parser.add_argument("--include-known", action="store_true",
                        help="Keep drugs already indicated for the disease.")
    parser.add_argument("--device", default="auto")
    parser.add_argument("--processed-dir", default=str(DEFAULT_PROCESSED_DIR))
    parser.add_argument("--experiment-dir", default=str(DEFAULT_EXPERIMENT_DIR))
    args = parser.parse_args(argv)

    run_dir = resolve_run_dir(args.run, args.experiment_dir)
    config = read_json(run_dir / "config.json")
    device = pick_device(args.device)

    disease = find_disease(args.disease, args.processed_dir)

    graph = load_graph(config["variant"], args.processed_dir, verbose=False)
    evaluation = load_evaluation(graph, "validation", args.processed_dir)
    model, _ = load_trained_model(run_dir, graph, device)

    disease_index = graph.entity_to_index[f"DISEASE::{disease['disease_id']}"]

    entities = model.entity_representations(full_message_graph(model, graph, device))
    relation_vector = model.relation_representations()[graph.target_relation_index]

    scores = model.score_heads(
        entities,
        relation_vector,
        torch.tensor([disease_index], device=device),
        evaluation.candidate_index.to(device),
    )[0].float().cpu().numpy()

    known = set(
        evaluation.known_indications
        .filter(pl.col("disease_id") == disease["disease_id"])["drug_id"]
        .to_list()
    )

    in_training = graph.triples[
        (graph.triples[:, 1] == graph.target_relation_index)
        & (graph.triples[:, 2] == disease_index)
    ]
    train_known = set(
        graph.entity_ids[h][len("DRUG::"):] for h in in_training[:, 0].tolist()
    )

    ranking = (
        evaluation.candidate_drugs
        .select(["drug_id", "drug_name"])
        .with_columns(
            pl.Series("score", scores),
            pl.Series(
                "training_indications",
                training_positive_counts(graph, evaluation.candidate_index),
            ),
            pl.col("drug_id").is_in(list(known)).alias("known_indication"),
            pl.col("drug_id").is_in(list(train_known)).alias("in_training_graph"),
        )
        .sort("score", descending=True)
        .with_row_index("rank_all", offset=1)
    )

    if not args.include_known:
        ranking = ranking.filter(~pl.col("known_indication"))

    top = ranking.head(args.top_k).with_row_index("rank", offset=1)

    output_dir = run_dir / "rankings"
    output_dir.mkdir(exist_ok=True)
    safe_id = re.sub(r"[^A-Za-z0-9_.-]", "_", disease["disease_id"])
    output_path = output_dir / f"{safe_id}.csv"
    top.write_csv(output_path)

    print(f"ATHAR - {config['model']} on {config['variant']}")
    print(f"Disease: {disease['disease_name']} ({disease['disease_id']})")
    print(f"Known indicated drugs: {len(known)} "
          f"({'shown' if args.include_known else 'excluded'})\n")

    with pl.Config(tbl_rows=args.top_k, float_precision=4, fmt_str_lengths=40):
        print(top.select(["rank", "drug_name", "drug_id", "score",
                          "known_indication", "training_indications"]))

    print(f"\nSaved: {output_path}")


if __name__ == "__main__":
    main()
