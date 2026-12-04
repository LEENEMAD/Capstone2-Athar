"""Regression tests for ATHAR's actual validation parquet column schema."""
import numpy as np
import pytest

from src.models.evidence_validation import check_train_graph_holdout_separation


class QueryTable:
    columns = ["split", "true_drug_id", "true_drug_entity_id", "drug_name",
               "disease_id", "disease_entity_id", "disease_name",
               "relation", "known_positive_drugs"]

    def __init__(self, drug="DRUG::CHEMBL100", disease="DISEASE::EFO_0000001"):
        self.drug = drug
        self.disease = disease
        self.height = 1

    def select(self, *columns):
        assert columns == ("true_drug_entity_id", "disease_entity_id")
        return self

    def iter_rows(self):
        yield self.drug, self.disease


class Eval:
    def __init__(self, **kwargs):
        self.queries = QueryTable(**kwargs)


class Graph:
    target_relation_index = 2
    entity_to_index = {
        "DRUG::CHEMBL100": 0,
        "GENE::G1": 1,
        "DISEASE::EFO_0000001": 3,
    }
    triples = np.array([[0, 0, 1], [3, 1, 1]], dtype=np.int64)


def test_real_evaluation_column_names_are_supported():
    result = check_train_graph_holdout_separation(Graph(), Eval())
    assert result == {"checked_validation_queries": 1, "direct_training_edge_overlap": 0}


def test_detects_validation_indication_present_in_train_graph():
    graph = Graph()
    graph.triples = np.concatenate((graph.triples, [[0, 2, 3]]))
    with pytest.raises(ValueError, match="LEAKAGE"):
        check_train_graph_holdout_separation(graph, Eval())


def test_missing_entity_cannot_silently_pass_leakage_check():
    with pytest.raises(ValueError, match="Cannot certify"):
        check_train_graph_holdout_separation(Graph(), Eval(drug="DRUG::MISSING"))
