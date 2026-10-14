"""
ATHAR Phase 3 - Similarity ("guilt by association") scorers.

No training: each scorer ranks candidate drugs for a disease from simple
overlaps in the TRAINING graph (training INDICATION edges, drug-gene and
disease-gene edges). Validation and test indications are never used.

    drug_by_diseases  drugs that treat the same diseases as this disease's drugs
    drug_by_genes     drugs that hit the same genes as this disease's drugs
    disease_by_genes  drugs of diseases that share genes with this disease
    disease_by_drugs  drugs of diseases that share drugs with this disease
    target_overlap    genes shared by the drug's targets and the disease

    from src.models.similarity import similarity_scores
    scores = similarity_scores(graph, evaluation)   # {name: (queries, candidates)}
"""

import numpy as np
import scipy.sparse as sp

SCORER_NAMES = [
    "drug_by_diseases",
    "drug_by_genes",
    "disease_by_genes",
    "disease_by_drugs",
    "target_overlap",
]

NEIGHBOUR_DISEASES = 50

# Similarity is raised to this power before borrowing a neighbour's drugs,
# so the closest diseases count most (chosen on validation: plateau at 2-3).
NEIGHBOUR_POWER = {"disease_by_genes": 2, "disease_by_drugs": 3}


def _binary(rows, cols, shape):
    data = np.ones(len(rows), dtype=np.float32)
    matrix = sp.csr_matrix((data, (rows, cols)), shape=shape)
    matrix.data[:] = 1.0
    return matrix


def _l2_rows(matrix):
    norms = np.sqrt(np.asarray(matrix.multiply(matrix).sum(axis=1))).ravel()
    norms[norms == 0] = 1.0
    return sp.diags(1.0 / norms) @ matrix


def _top_k_rows(dense, k):
    """Keep the k largest values per row, zero the rest."""
    if dense.shape[1] <= k:
        return dense
    cut = np.partition(dense, -k, axis=1)[:, -k][:, None]
    return np.where(dense >= cut, dense, 0.0)


def similarity_scores(graph, evaluation):

    triples = graph.triples.numpy()
    types = np.asarray(graph.entity_types)[graph.entity_type_index.numpy()]
    n = graph.num_entities

    heads, rels, tails = triples[:, 0], triples[:, 1], triples[:, 2]
    is_indication = rels == graph.target_relation_index

    # Matrices over the full entity index space (sparse).
    indication = _binary(tails[is_indication], heads[is_indication], (n, n))     # disease x drug
    drug_gene_mask = (types[heads] == "DRUG") & (types[tails] == "GENE")
    disease_gene_mask = (types[heads] == "DISEASE") & (types[tails] == "GENE")
    drug_gene = _binary(heads[drug_gene_mask], tails[drug_gene_mask], (n, n))     # drug x gene
    disease_gene = _binary(heads[disease_gene_mask], tails[disease_gene_mask], (n, n))

    queries = evaluation.query_disease_index.numpy()
    candidates = evaluation.candidate_index.numpy()

    known = indication[queries]                     # (Q, n) training drugs of each query disease
    scores = {}

    # Drugs similar to the disease's known drugs.
    for name, profile in [
        ("drug_by_diseases", indication.T.tocsr()),  # drug x disease
        ("drug_by_genes", drug_gene),                # drug x gene
    ]:
        unit = _l2_rows(profile)
        scores[name] = np.asarray(((known @ unit) @ unit[candidates].T).todense())

    # Drugs of diseases similar to this disease (top neighbours only).
    for name, profile in [
        ("disease_by_genes", disease_gene),          # disease x gene
        ("disease_by_drugs", indication),            # disease x drug
    ]:
        unit = _l2_rows(profile)
        similarity = np.asarray((unit[queries] @ unit.T).todense())
        similarity[np.arange(len(queries)), queries] = 0.0      # not itself
        similarity = _top_k_rows(similarity, NEIGHBOUR_DISEASES) ** NEIGHBOUR_POWER[name]
        similarity = sp.csr_matrix(similarity)
        scores[name] = np.asarray((similarity @ indication[:, candidates]).todense())

    # Mechanism: overlap between drug targets and disease genes.
    overlap = disease_gene[queries] @ drug_gene[candidates].T
    disease_size = np.sqrt(np.asarray(disease_gene[queries].sum(axis=1))).ravel() + 1.0
    drug_size = np.sqrt(np.asarray(drug_gene[candidates].sum(axis=1))).ravel() + 1.0
    scores["target_overlap"] = np.asarray(overlap.todense()) / disease_size[:, None] / drug_size[None, :]

    return {name: scores[name].astype(np.float64) for name in SCORER_NAMES}
