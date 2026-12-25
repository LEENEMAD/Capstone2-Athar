import numpy as np
import scipy.sparse as sp
import pytest
from src.models.evidence_specificity_validation import (
    gene_specificity_idf, weighted_overlap, grouped_model_selection,
)


def test_rare_disease_gene_gets_higher_idf():
    pairs = np.array([[0, 3], [1, 3], [2, 3], [0, 4]])
    idf = gene_specificity_idf(pairs, n_diseases=3, n_entities=5)
    assert idf[4] > idf[3]


def test_duplicate_training_edge_does_not_inflate_degree():
    pairs = np.array([[0, 3], [0, 3], [1, 3]])
    idf = gene_specificity_idf(pairs, 3, 5)
    expected = 1 + np.log(4 / 3)
    assert idf[3] == pytest.approx(expected)


def test_reject_out_of_range_indices():
    with pytest.raises(ValueError):
        gene_specificity_idf(np.array([[0, 5]]), 3, 5)


def test_reject_gene_count_exceeding_disease_count():
    with pytest.raises(ValueError):
        gene_specificity_idf(np.array([[0, 3], [1, 3], [2, 3]]), 2, 5)


def test_constant_weights_match_original_overlap():
    drug = sp.csr_matrix([[1., 0.], [.5, 0.], [0., 1.]])
    disease = sp.csr_matrix([[1., 1.], [0., 1.]])
    inverse = np.array([0, 1])
    res = weighted_overlap(drug, disease, inverse, np.ones(2))
    assert res.shape == (2, 3)
    assert res[0, 0] == pytest.approx(1/np.sqrt(2))
    assert res[1, 2] == pytest.approx(1.)


def test_rare_gene_boosted_relative_to_common_gene():
    drug = sp.csr_matrix([[1., 0.], [0., 1.]])
    disease = sp.csr_matrix([[1., 1.]])
    scores = weighted_overlap(drug, disease, np.array([0]), np.array([1., 3.]))
    assert scores[0, 1] > scores[0, 0]


def test_bad_weight_dimensions_rejected():
    with pytest.raises(ValueError):
        weighted_overlap(sp.csr_matrix([[1., 2.]]), sp.csr_matrix([[1., 2.]]), np.array([0]), np.ones(3))


def test_grouped_cv_does_not_select_using_heldout_diseases():
    # Five diseases, one query each. On four training diseases the baseline
    # is better, while the final held-out disease strongly favors the variant.
    diseases = ['D1', 'D2', 'D3', 'D4', 'D5']
    ranks = {'baseline': np.array([1., 1., 1., 1., 9.]),
             'experimental': np.array([9., 9., 9., 9., 1.])}
    oof, selected, _ = grouped_model_selection(ranks, diseases, folds=5, seed=42)
    assert selected[diseases.index('D5')] == 'baseline'
    assert oof[diseases.index('D5')] == 9


def test_grouped_cv_detects_missing_baseline():
    with pytest.raises(ValueError):
        grouped_model_selection({'variant': np.array([1, 2])}, ['A', 'B'], folds=2)
