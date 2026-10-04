"""
Load a Phase 2 model graph variant and the frozen evaluation files
into integer-indexed tensors that every Phase 3 model shares.

Entities are sorted by (entity_type, entity_id), so every entity type
occupies one contiguous index range. This makes type-constrained
negative sampling a single vectorised operation.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import polars as pl
import torch


PROJECT_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_PROCESSED_DIR = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "optimuskg"
)

DEFAULT_EXPERIMENT_DIR = PROJECT_ROOT / "experiments"

GRAPH_VARIANTS = ["full", "score_001", "score_005"]

TARGET_RELATION = "DRUG_DISEASE::INDICATION"


@dataclass
class GraphData:
    variant: str
    entity_ids: list
    entity_to_index: dict
    entity_types: list
    entity_type_index: torch.Tensor   # (N,) type id of every entity
    type_start: torch.Tensor          # (T,) first entity index of each type
    type_count: torch.Tensor          # (T,) number of entities of each type
    relations: list
    relation_to_index: dict
    triples: torch.Tensor             # (E, 3) head, relation, tail
    target_relation_index: int

    @property
    def num_entities(self):
        return len(self.entity_ids)

    @property
    def num_relations(self):
        return len(self.relations)

    def target_triple_ids(self):
        return torch.nonzero(
            self.triples[:, 1] == self.target_relation_index
        ).squeeze(1)


@dataclass
class EvaluationData:
    candidate_drugs: pl.DataFrame
    candidate_index: torch.Tensor     # (C,) entity index of each candidate drug
    known_indications: pl.DataFrame
    queries: pl.DataFrame
    query_disease_index: torch.Tensor # (Q,) entity index of each query disease
    split: str


def graph_dir(processed_dir, variant):
    return Path(processed_dir) / "model_graphs" / variant


def evaluation_dir(processed_dir):
    return Path(processed_dir) / "evaluation" / "transductive"


def load_graph(variant, processed_dir=DEFAULT_PROCESSED_DIR, verbose=True):

    if variant not in GRAPH_VARIANTS:
        raise ValueError(
            f"Unknown graph variant {variant!r}. "
            f"Expected one of {GRAPH_VARIANTS}."
        )

    variant_dir = graph_dir(processed_dir, variant)

    # =================================================
    # Entity vocabulary, contiguous per entity type
    # =================================================

    nodes = (
        pl.read_parquet(
            variant_dir / "nodes.parquet",
            columns=["entity_id", "entity_type"],
        )
        .unique()
        .sort(["entity_type", "entity_id"])
        .with_row_index("entity_index")
    )

    entity_ids = nodes["entity_id"].to_list()

    if len(entity_ids) != len(set(entity_ids)):
        raise ValueError(
            f"{variant}: nodes.parquet assigns more than one type "
            "to the same entity_id."
        )

    entity_types = sorted(nodes["entity_type"].unique().to_list())
    type_to_index = {name: i for i, name in enumerate(entity_types)}

    type_ranges = (
        nodes
        .group_by("entity_type")
        .agg(
            pl.col("entity_index").min().alias("start"),
            pl.len().alias("count"),
        )
    )

    type_start = torch.zeros(len(entity_types), dtype=torch.long)
    type_count = torch.zeros(len(entity_types), dtype=torch.long)

    for row in type_ranges.iter_rows(named=True):
        index = type_to_index[row["entity_type"]]
        type_start[index] = row["start"]
        type_count[index] = row["count"]

    entity_type_index = torch.from_numpy(
        nodes["entity_type"]
        .replace_strict(type_to_index, return_dtype=pl.Int64)
        .to_numpy()
        .copy()
    )

    # =================================================
    # Relation vocabulary
    # =================================================

    edges = pl.read_parquet(
        variant_dir / "edges.parquet",
        columns=["source_id", "relation", "target_id"],
    )

    relations = sorted(edges["relation"].unique().to_list())
    relation_to_index = {name: i for i, name in enumerate(relations)}

    if TARGET_RELATION not in relation_to_index:
        raise ValueError(
            f"{variant}: target relation {TARGET_RELATION} is missing."
        )

    # =================================================
    # Integer triples
    # =================================================

    entity_lookup = nodes.select(["entity_id", "entity_index"])

    indexed = (
        edges
        .join(
            entity_lookup.rename(
                {"entity_id": "source_id", "entity_index": "head"}
            ),
            on="source_id",
            how="left",
        )
        .join(
            entity_lookup.rename(
                {"entity_id": "target_id", "entity_index": "tail"}
            ),
            on="target_id",
            how="left",
        )
        .with_columns(
            pl.col("relation")
            .replace_strict(relation_to_index, return_dtype=pl.Int64)
            .alias("rel")
        )
    )

    dangling = indexed.filter(
        pl.col("head").is_null() | pl.col("tail").is_null()
    ).height

    if dangling:
        raise ValueError(
            f"{variant}: {dangling:,} edges reference unknown nodes."
        )

    triples = torch.from_numpy(
        indexed
        .select(
            pl.col("head").cast(pl.Int64),
            pl.col("rel"),
            pl.col("tail").cast(pl.Int64),
        )
        .to_numpy()
        .copy()
    )

    graph = GraphData(
        variant=variant,
        entity_ids=entity_ids,
        entity_to_index={e: i for i, e in enumerate(entity_ids)},
        entity_types=entity_types,
        entity_type_index=entity_type_index,
        type_start=type_start,
        type_count=type_count,
        relations=relations,
        relation_to_index=relation_to_index,
        triples=triples,
        target_relation_index=relation_to_index[TARGET_RELATION],
    )

    if verbose:
        print(f"\nGRAPH VARIANT: {variant}")
        print("-" * (15 + len(variant)))
        print(f"Entities:  {graph.num_entities:,}")
        print(f"Relations: {graph.num_relations:,}")
        print(f"Triples:   {triples.shape[0]:,}")
        print(
            "Training INDICATION triples: "
            f"{graph.target_triple_ids().numel():,}"
        )

    return graph


def load_evaluation(graph, split, processed_dir=DEFAULT_PROCESSED_DIR):
    """
    Load candidate drugs, known positives and the queries of one split.

    split must be "validation" or "test". Use "test" only for the final,
    locked configuration (see final_test.py).
    """

    if split not in ("validation", "test"):
        raise ValueError(f"Unknown split {split!r}.")

    eval_dir = evaluation_dir(processed_dir)

    candidate_drugs = pl.read_parquet(eval_dir / "candidate_drugs.parquet")
    known_indications = pl.read_parquet(
        eval_dir / "known_indications.parquet"
    )
    queries = pl.read_parquet(eval_dir / f"{split}_queries.parquet")

    candidate_index = _lookup(
        graph, candidate_drugs["entity_id"].to_list(), "candidate drugs"
    )
    query_disease_index = _lookup(
        graph, queries["disease_entity_id"].to_list(), f"{split} diseases"
    )

    return EvaluationData(
        candidate_drugs=candidate_drugs,
        candidate_index=candidate_index,
        known_indications=known_indications,
        queries=queries,
        query_disease_index=query_disease_index,
        split=split,
    )


def _lookup(graph, entity_ids, label):

    missing = [e for e in entity_ids if e not in graph.entity_to_index]

    if missing:
        raise ValueError(
            f"{graph.variant}: {len(missing):,} {label} are not in the "
            f"graph, e.g. {missing[:3]}"
        )

    return torch.tensor(
        [graph.entity_to_index[e] for e in entity_ids],
        dtype=torch.long,
    )


def training_positive_counts(graph, candidate_index):
    """Training INDICATION count of every candidate drug."""

    target = graph.triples[
        graph.triples[:, 1] == graph.target_relation_index
    ]

    counts = np.bincount(
        target[:, 0].numpy(), minlength=graph.num_entities
    )

    return counts[candidate_index.numpy()]
