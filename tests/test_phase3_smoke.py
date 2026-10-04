"""
End-to-end smoke test for the Phase 3 code on a tiny synthetic graph
that uses the exact file layout produced by Phase 2. It needs no real
OptimusKG data and runs in well under a minute on CPU.

    python -m pytest tests/test_phase3_smoke.py -q
    python tests/test_phase3_smoke.py
"""

from pathlib import Path
import sys
import tempfile

import numpy as np
import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.models import baselines, compare_results, final_test, rank_candidates, train  # noqa: E402
from src.models.common import read_json  # noqa: E402


def write_synthetic_data(processed_dir, seed=0):
    """
    Planted structure: every disease is linked to a few genes, and a drug
    is indicated for a disease when it targets one of those genes. A
    graph model can learn this; a random ranker cannot.
    """

    rng = np.random.default_rng(seed)

    drugs = [f"DB{i:04d}" for i in range(60)]
    diseases = [f"MONDO:{i:04d}" for i in range(30)]
    genes = [f"ENSG{i:04d}" for i in range(80)]
    pathways = [f"R-HSA-{i}" for i in range(10)]

    drug_genes = {d: rng.choice(genes, 2, replace=False) for d in drugs}
    disease_genes = {d: rng.choice(genes, 6, replace=False) for d in diseases}

    indications = sorted(
        {
            (drug, disease)
            for drug in drugs
            for disease in diseases
            if set(drug_genes[drug]) & set(disease_genes[disease])
        }
    )

    indications = pl.DataFrame(
        {
            "drug_id": [d for d, _ in indications],
            "disease_id": [s for _, s in indications],
        }
    ).with_columns(
        (pl.lit("Drug ") + pl.col("drug_id")).alias("drug_name"),
        (pl.lit("Disease ") + pl.col("disease_id")).alias("disease_name"),
    )

    shuffled = indications.sample(fraction=1.0, shuffle=True, seed=seed)
    held_out = max(4, shuffled.height // 10)

    validation = shuffled[:held_out]
    test = shuffled[held_out:2 * held_out]
    train_split = shuffled[2 * held_out:]

    # ---------------------------------------------
    # Graph edges (same columns as build_model_graphs.py)
    # ---------------------------------------------

    def edges(source_type, sources, relation, target_type, targets):
        return pl.DataFrame(
            {
                "source_raw_id": sources,
                "source_type": source_type,
                "source_id": [f"{source_type}::{s}" for s in sources],
                "relation": relation,
                "target_raw_id": targets,
                "target_type": target_type,
                "target_id": [f"{target_type}::{t}" for t in targets],
                "undirected": False,
            }
        )

    drug_gene_pairs = [(d, g) for d in drugs for g in drug_genes[d]]
    disease_gene_pairs = [(d, g) for d in diseases for g in disease_genes[d]]
    pathway_gene_pairs = [(p, g) for p in pathways for g in rng.choice(genes, 8, replace=False)]
    contra_pairs = [(drugs[i], diseases[i % len(diseases)]) for i in range(0, 60, 3)]

    graph_edges = pl.concat(
        [
            edges("DRUG", train_split["drug_id"].to_list(), "DRUG_DISEASE::INDICATION",
                  "DISEASE", train_split["disease_id"].to_list()),
            edges("DRUG", [d for d, _ in contra_pairs], "DRUG_DISEASE::CONTRAINDICATION",
                  "DISEASE", [s for _, s in contra_pairs]),
            edges("DRUG", [d for d, _ in drug_gene_pairs], "DRUG_GENE::TARGET",
                  "GENE", [g for _, g in drug_gene_pairs]),
            edges("PATHWAY", [p for p, _ in pathway_gene_pairs], "PATHWAY_GENE::INTERACTS_WITH",
                  "GENE", [g for _, g in pathway_gene_pairs]),
            edges("DISEASE", [d for d, _ in disease_gene_pairs], "DISEASE_GENE::ASSOCIATED_WITH",
                  "GENE", [g for _, g in disease_gene_pairs]),
        ]
    )

    nodes = pl.concat(
        [
            graph_edges.select(
                pl.col("source_id").alias("entity_id"),
                pl.col("source_raw_id").alias("raw_id"),
                pl.col("source_type").alias("entity_type"),
            ),
            graph_edges.select(
                pl.col("target_id").alias("entity_id"),
                pl.col("target_raw_id").alias("raw_id"),
                pl.col("target_type").alias("entity_type"),
            ),
        ]
    ).unique()

    for variant in ["full", "score_001", "score_005"]:
        variant_dir = processed_dir / "model_graphs" / variant
        variant_dir.mkdir(parents=True)
        graph_edges.write_parquet(variant_dir / "edges.parquet")
        nodes.write_parquet(variant_dir / "nodes.parquet")

    # ---------------------------------------------
    # Evaluation files (same columns as prepare_evaluation_harness.py)
    # ---------------------------------------------

    eval_dir = processed_dir / "evaluation" / "transductive"
    eval_dir.mkdir(parents=True)

    graph_drugs = set(nodes.filter(pl.col("entity_type") == "DRUG")["raw_id"].to_list())

    pl.DataFrame({"drug_id": sorted(graph_drugs)}).with_columns(
        (pl.lit("Drug ") + pl.col("drug_id")).alias("drug_name"),
        (pl.lit("DRUG::") + pl.col("drug_id")).alias("entity_id"),
    ).write_parquet(eval_dir / "candidate_drugs.parquet")

    indications.select(["drug_id", "disease_id"]).write_parquet(
        eval_dir / "known_indications.parquet"
    )
    indications.write_parquet(processed_dir / "indications.parquet")

    positive_counts = indications.group_by("disease_id").agg(
        pl.col("drug_id").n_unique().alias("known_positive_drugs")
    )

    for name, split in [("validation", validation), ("test", test)]:
        split.join(positive_counts, on="disease_id").select(
            pl.lit(name).alias("split"),
            pl.col("drug_id").alias("true_drug_id"),
            (pl.lit("DRUG::") + pl.col("drug_id")).alias("true_drug_entity_id"),
            "drug_name",
            "disease_id",
            (pl.lit("DISEASE::") + pl.col("disease_id")).alias("disease_entity_id"),
            "disease_name",
            pl.lit("DRUG_DISEASE::INDICATION").alias("relation"),
            "known_positive_drugs",
        ).write_parquet(eval_dir / f"{name}_queries.parquet")


def test_phase3_pipeline_end_to_end():

    with tempfile.TemporaryDirectory() as tmp:

        processed_dir = Path(tmp) / "processed"
        experiment_dir = Path(tmp) / "experiments"
        write_synthetic_data(processed_dir)

        common = [
            "--processed-dir", str(processed_dir),
            "--experiment-dir", str(experiment_dir),
        ]

        baselines.main(["--variant", "score_005", *common])

        mrr = {}

        for model in ["transe", "distmult", "complex", "rgcn"]:
            run_dir = train.main(
                [
                    "--model", model,
                    "--variant", "score_005",
                    "--dim", "32",
                    "--epochs", "30",
                    "--batch-size", "256",
                    "--lr", "0.01",
                    "--negatives", "8",
                    "--eval-every", "10",
                    "--rgcn-graph-edges", "500",
                    "--device", "cpu",
                    "--run-name", model,
                    *common,
                ]
            )
            metrics = read_json(run_dir / "metrics.json")["validation"]
            mrr[model] = metrics["MRR"]
            assert (run_dir / "model.pt").exists()
            assert 0.0 < metrics["MRR"] <= 1.0

        compare_results.main(common[2:])
        assert (experiment_dir / "leaderboard.csv").exists()

        rank_candidates.main(
            ["--run", "distmult", "--disease", "MONDO:0001", "--device", "cpu", *common]
        )
        assert (experiment_dir / "runs" / "distmult" / "rankings" / "MONDO_0001.csv").exists()

        final_test.main(["--run", "distmult", "--confirm-locked", "--device", "cpu", *common])
        assert (experiment_dir / "runs" / "distmult" / "test_metrics.json").exists()

        random_mrr = pl.read_csv(experiment_dir / "leaderboard.csv").filter(
            pl.col("model") == "random"
        )["MRR"][0]

        print("\nSmoke-test validation MRR:", mrr, "random:", round(random_mrr, 4))

        # The planted signal should be learnable by at least one model.
        assert max(mrr.values()) > random_mrr


if __name__ == "__main__":
    test_phase3_pipeline_end_to_end()
    print("\nPASS - Phase 3 pipeline runs end to end.")
