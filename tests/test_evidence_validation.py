"""Fast unit tests for the experimental Phase 3 validation extension."""
import numpy as np
import pytest

from src.models.evidence_validation import (
    bootstrap_delta_ci,
    disease_group_folds,
    grouped_cv,
    mechanism_overlap,
    metrics_from_ranks,
    relation_weight,
    standardise_rows,
)


class DummyGraph:
    entity_ids = ["DRUG::A", "DRUG::B", "DISEASE::D", "GENE::X", "GENE::Y"]
    relations = ["DRUG_GENE::INHIBITOR", "DRUG_GENE::TRANSPORTER",
                 "DISEASE_GENE::ASSOCIATED_WITH", "DRUG_DISEASE::INDICATION"]
    # A inhibits X, B transports X; D links X, Y
    triples = np.array([[0, 0, 3], [1, 1, 3], [2, 2, 3], [2, 2, 4]])


class DummyEvaluation:
    candidate_index = np.array([0, 1])
    query_disease_index = np.array([2, 2])


def test_mechanistic_action_beats_transporter():
    score = mechanism_overlap(DummyGraph(), DummyEvaluation())
    assert score.shape == (2, 2)
    assert np.all(score[:, 0] > score[:, 1])
    assert 10 < score[0, 0] / score[0, 1] < 30


def test_graph_edge_duplication_does_not_inflate_score():
    graph = DummyGraph()
    graph.triples = np.concatenate([graph.triples, [graph.triples[0]]])
    assert np.allclose(mechanism_overlap(graph, DummyEvaluation()),
                       mechanism_overlap(DummyGraph(), DummyEvaluation()))


def test_irrelevant_gene_no_overlap():
    graph = DummyGraph()
    graph.triples = np.array([[0, 0, 4], [1, 1, 4], [2, 2, 3]])
    assert not mechanism_overlap(graph, DummyEvaluation()).any()


def test_mechanism_heuristic_weights():
    assert relation_weight("DRUG_GENE::INHIBITOR") > relation_weight("DRUG_GENE::TARGET")
    assert relation_weight("DRUG_GENE::TARGET") > relation_weight("DRUG_GENE::CARRIER")


def test_standardising_zero_row_safe():
    actual = standardise_rows([[0, 0, 0], [2, 3, 4]])
    assert np.isfinite(actual).all()
    assert np.allclose(actual[0], [0, 0, 0])


def test_grouped_folds_do_not_split_disease():
    ids = np.array(["A", "A", "B", "C", "C", "D"])
    folds = disease_group_folds(ids, n_folds=2, seed=1)
    assert (np.sum(folds, axis=0) == 1).all()
    for disease in set(ids):
        assert any(np.all(mask[ids == disease]) for mask in folds)


def test_cv_tunes_weight_only_using_other_diseases():
    ids = np.array(["A", "A", "B", "B", "C", "C", "D", "D"])
    ranks = np.array([[1, 4, 1, 4, 1, 4, 1, 4],
                      [2, 2, 2, 2, 2, 2, 2, 2]], dtype=float)
    oof, selected, fold = grouped_cv(ranks, [0.0, 0.2], ids, n_folds=2)
    assert len(oof) == len(ids)
    assert np.isfinite(selected).all()
    assert {x["selected_weight"] for x in fold}.issubset({0.0, 0.2})


def test_cv_prefers_baseline_on_equal_scores():
    ids = ["A", "B", "C", "D"]
    oof, selected, _ = grouped_cv(np.ones((2, 4)), [0, 0.1], ids, n_folds=2)
    assert np.all(selected == 0)


def test_metrics_perfect():
    result = metrics_from_ranks([1, 1, 1])
    assert result["MRR"] == 1.0 and result["Hits@10"] == 1.0


def test_metrics_reject_invalid_ranks():
    with pytest.raises(ValueError):
        metrics_from_ranks([0, 2])


def test_paired_bootstrap_zero_difference():
    ci = bootstrap_delta_ci([1, 2, 10], [1, 2, 10], ["A", "A", "B"], draws=30)
    assert ci == [0.0, 0.0]


def test_no_test_option():
    # CLI rejects test; even the helper never imports or uses test data.
    import argparse
    from src.models.evidence_validation import main
    with pytest.raises(SystemExit):
        main(["--split", "test"])


def test_fold_never_chooses_on_its_own_disease():
    ids = ["A", "A", "B", "B"]
    # Every fold prefers the weight that performs WORST on its own disease,
    # because only the OTHER disease is used to choose the weight.
    ranks = np.array([[1, 1, 10, 10], [10, 10, 1, 1]], dtype=float)
    oof, _, _ = grouped_cv(ranks, [0.0, 0.2], ids, n_folds=2, seed=3)
    assert np.array_equal(oof, [10, 10, 10, 10])


class FakeQueries:
    columns = ["true_drug_entity_id", "disease_entity_id"]
    height = 1

    def select(self, *cols):
        return self

    def iter_rows(self):
        yield ("DRUG::A", "DISEASE::D")


class FakeEvalForLeakage:
    queries = FakeQueries()


def test_validation_edge_leakage_is_detected():
    from src.models.evidence_validation import check_train_graph_holdout_separation
    graph = DummyGraph()
    graph.target_relation_index = 3
    graph.entity_to_index = {name: idx for idx, name in enumerate(graph.entity_ids)}
    graph.triples = np.concatenate([graph.triples, [[0, 3, 2]]], axis=0)
    with pytest.raises(ValueError, match="LEAKAGE"):
        check_train_graph_holdout_separation(graph, FakeEvalForLeakage())


def test_no_validation_edge_leakage():
    from src.models.evidence_validation import check_train_graph_holdout_separation
    graph = DummyGraph()
    graph.target_relation_index = 3
    graph.entity_to_index = {name: idx for idx, name in enumerate(graph.entity_ids)}
    result = check_train_graph_holdout_separation(graph, FakeEvalForLeakage())
    assert result["direct_training_edge_overlap"] == 0
