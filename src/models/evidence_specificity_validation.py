"""ATHAR: experimental disease-gene-specificity ranking (VALIDATION ONLY).

Run from the ATHAR root:
    python -m src.models.evidence_specificity_validation --device cpu

Purely an exploratory validation comparison. Does not train or change the locked
model, run a test split, or overwrite existing ATHAR exports.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np
import scipy.sparse as sp

from src.models.evidence_validation import (
    _np, _sparse_paths, standardise_rows, disease_group_folds,
    bootstrap_delta_ci, metrics_from_ranks, check_train_graph_holdout_separation,
)

ALPHAS = (0.0, 0.5, 1.0)
EXTRA_WEIGHTS = (0.02,)  # frozen from v1 before exploring new gene specificity


def gene_specificity_idf(disease_gene_pairs: np.ndarray, n_diseases: int,
                         n_entities: int) -> np.ndarray:
    """Training graph global-IDF: rare disease genes get higher weights.

    Input pairs have *entity indices* (disease, gene), and duplicates are
    removed. No validation/test label or Phase 4/5 export is consulted.
    """
    pairs = np.asarray(disease_gene_pairs, dtype=np.int64)
    if pairs.ndim != 2 or pairs.shape[1] != 2:
        raise ValueError('Expected (disease_entity_idx, gene_entity_idx) pairs')
    if n_diseases < 1 or n_entities < 1:
        raise ValueError('Invalid graph dimensions')
    if len(pairs) and (pairs.min() < 0 or pairs.max() >= n_entities):
        raise ValueError('Entity index outside graph bounds')
    unique_pairs = np.unique(pairs, axis=0)
    gene_degree = np.bincount(unique_pairs[:, 1], minlength=n_entities) if len(unique_pairs) \
        else np.zeros(n_entities, dtype=np.int64)
    if np.any(gene_degree > n_diseases):
        raise ValueError('More disease associations than disease entities')
    return 1.0 + np.log((n_diseases + 1.0) / (gene_degree + 1.0))


def idf_from_training_graph(graph) -> np.ndarray:
    """Read only the training graph's disease-to-gene association edges."""
    relation_name = 'DISEASE_GENE::ASSOCIATED_WITH'
    if relation_name not in graph.relation_to_index:
        raise ValueError(f'Missing training-graph relation: {relation_name}')
    triples = _np(graph.triples)
    edges = triples[triples[:, 1] == graph.relation_to_index[relation_name]]
    mask = np.asarray([graph.entity_ids[i].startswith('DISEASE::') and
                       graph.entity_ids[j].startswith('GENE::') for i, j in edges[:, (0, 2)]],
                      dtype=bool)
    pairs = edges[mask][:, (0, 2)]
    n_diseases = sum(e.startswith('DISEASE::') for e in graph.entity_ids)
    return gene_specificity_idf(pairs, n_diseases, len(graph.entity_ids))


def weighted_overlap(drug: sp.csr_matrix, disease: sp.csr_matrix,
                     inverse: np.ndarray, gene_weight: np.ndarray) -> np.ndarray:
    """Training-graph overlap; original distinct-gene denominators retained.

    drug: (candidate, gene) weighted by drug-gene relation type;
    disease: (unique validation disease, gene) binary; inverse maps each query
    to a row of disease. gene_weight applies common-gene discounting only.
    """
    gene_weight = np.asarray(gene_weight, dtype=float)
    inverse = np.asarray(inverse, dtype=np.int64)
    if gene_weight.shape != (drug.shape[1],) or disease.shape[1] != drug.shape[1]:
        raise ValueError('Incompatible gene dimensions')
    if len(inverse) and (inverse.min() < 0 or inverse.max() >= disease.shape[0]):
        raise ValueError('Disease index outside matrix bounds')
    if np.any(gene_weight < 0) or not np.isfinite(gene_weight).all():
        raise ValueError('Invalid gene weights')
    drug_count = np.diff(drug.indptr).astype(float)
    disease_count = np.diff(disease.indptr).astype(float)
    denominator = (np.sqrt(np.maximum(disease_count[inverse], 1.0))[:, None] *
                   np.sqrt(np.maximum(drug_count, 1.0))[None, :])
    numerator = (disease[inverse].multiply(gene_weight) @ drug.T).toarray()
    return numerator / denominator


def grouped_model_selection(rank_by_key: dict[str, np.ndarray], disease_ids,
                            folds=5, seed=42):
    """Select an option on training diseases only, including unchanged baseline."""
    diseases = np.asarray(disease_ids, dtype=str)
    if 'baseline' not in rank_by_key:
        raise ValueError('Missing baseline')
    keys = list(rank_by_key)
    for key in keys:
        ranks = np.asarray(rank_by_key[key])
        if len(ranks) != len(diseases) or np.any(ranks < 1):
            raise ValueError(f'Invalid ranks for {key}')
    oof = np.zeros(len(diseases), dtype=np.float64)
    selected = np.empty(len(diseases), dtype=object)
    rows = []
    for fold, mask in enumerate(disease_group_folds(diseases, folds, seed), 1):
        train = ~mask
        train_mrr = {k: float(np.mean(1 / rank_by_key[k][train])) for k in keys}
        best = max(keys, key=lambda k: train_mrr[k])
        oof[mask] = rank_by_key[best][mask]
        selected[mask] = best
        rows.append({'fold': fold, 'query_count': int(mask.sum()),
                     'selected_config': best,
                     'baseline_mrr': float(np.mean(1 / rank_by_key['baseline'][mask])),
                     'selected_mrr': float(np.mean(1 / rank_by_key[best][mask]))})
    return oof, selected, rows


def run(args):
    import polars as pl
    from src.models.blend import all_member_scores, blend
    from src.models.common import read_json, pick_device, evaluate_scores
    from src.models.graph_data import DEFAULT_EXPERIMENT_DIR, DEFAULT_PROCESSED_DIR, load_graph, load_evaluation

    if args.split != 'validation':
        raise SystemExit('This exploration is validation only.')
    exp_dir = Path(DEFAULT_EXPERIMENT_DIR)
    processed_dir = Path(args.processed_dir or DEFAULT_PROCESSED_DIR)
    config = read_json(exp_dir / 'blends' / 'final_blend.json')
    if config.get('variant') != 'score_005':
        raise ValueError('Expected locked graph variant score_005')
    graph = load_graph('score_005', processed_dir, verbose=True)
    evaluation = load_evaluation(graph, 'validation', processed_dir)
    leakage_check = check_train_graph_holdout_separation(graph, evaluation)
    print('Computing original locked ensemble scores...')
    original = blend(all_member_scores(graph, evaluation, config, pick_device(args.device)), config['weights'])
    baseline_config = config.get('validation') or {}
    drug, disease, inverse = _sparse_paths(graph, evaluation.candidate_index, evaluation.query_disease_index)
    idf = idf_from_training_graph(graph)
    gene_global = np.fromiter((i for i, name in enumerate(graph.entity_ids) if name.startswith('GENE::')),
                              dtype=np.int64)
    gene_idf = idf[gene_global]
    disease_ids = evaluation.queries['disease_id'].to_numpy()
    rank_by_key = {}
    configs = [('baseline', None)] + [(f'alpha_{alpha:g}_w_0.02', alpha) for alpha in ALPHAS]
    print('Evaluating frozen weight 0.02 with alternative gene-specificity signals...')
    for key, alpha in configs:
        if alpha is None:
            scores = original
        else:
            signal = standardise_rows(weighted_overlap(drug, disease, inverse, gene_idf ** alpha))
            scores = original + 0.02 * signal
        _, rows = evaluate_scores(scores, evaluation)
        filtered_ranks = pl.DataFrame(rows)['filtered_rank'].to_numpy().astype(float)
        if len(filtered_ranks) != len(disease_ids):
            raise RuntimeError('Wrong number of evaluated queries')
        rank_by_key[key] = filtered_ranks
        print(f'  {key}: MRR={np.mean(1/filtered_ranks):.5f}, Hits@10={np.mean(filtered_ranks<=10):.4f}')
    oof, selected, folds = grouped_model_selection(rank_by_key, disease_ids, args.folds, args.seed)
    baseline = metrics_from_ranks(rank_by_key['baseline'])
    if baseline_config and abs(baseline['MRR'] - float(baseline_config.get('MRR', baseline['MRR']))) > 0.01:
        raise ValueError('Original model baseline disagrees with saved config')
    cv = metrics_from_ranks(oof)
    frozen_v1 = metrics_from_ranks(rank_by_key['alpha_0_w_0.02'])
    result = {
        'method': 'Exploratory validation of training-graph disease-gene IDF specificity',
        'split': 'validation', 'test_unused': True, 'weight_frozen_from_v1': 0.02,
        'gene_specificity_exponents': list(ALPHAS), 'folds': args.folds, 'seed': args.seed,
        'leakage_check': leakage_check,
        'baseline': baseline, 'frozen_v1_2_percent': frozen_v1,
        'variants_in_sample': {k: metrics_from_ranks(v) for k, v in rank_by_key.items()},
        'v2_disease_grouped_cv': cv, 'fold_details': folds,
        'delta_mrr_v2_cv_minus_baseline': cv['MRR'] - baseline['MRR'],
        'delta_mrr_v2_cv_minus_v1': cv['MRR'] - frozen_v1['MRR'],
        'paired_disease_bootstrap_ci_v2_minus_baseline': bootstrap_delta_ci(
            rank_by_key['baseline'], oof, disease_ids),
        'limitations': [
            'Repeated validation and tuning: do not report this as independent test evidence.',
            'Locked blend was already selected using the full validation set.',
            'Common-gene discounting is an experimental heuristic, not biological validation.',
            'Direct held-out indication edges are checked, but indirect leakage has not been ruled out.',
            'Do not deploy automatically; evaluate after freezing configuration on independent data.'
        ],
    }
    out = Path(args.output_dir or exp_dir / 'prioritization' / 'validation_specificity_v2')
    out.mkdir(parents=True, exist_ok=True)
    (out / 'comparison.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    with (out / 'query_comparison.csv').open('w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['disease_id', 'true_drug_id', 'baseline_rank', 'frozen_v1_rank',
                         'v2_grouped_cv_rank', 'v2_selected_config'])
        drug_col = 'true_drug_id' if 'true_drug_id' in evaluation.queries.columns else 'drug_id'
        for disease_id, drug_id, r0, r1, r2, key in zip(
                disease_ids, evaluation.queries[drug_col].to_list(),
                rank_by_key['baseline'], rank_by_key['alpha_0_w_0.02'], oof, selected):
            writer.writerow([disease_id, drug_id, int(r0), int(r1), int(r2), key])
    (out / 'REPORT.md').write_text(
        '# ATHAR gene-specificity research experiment (validation only)\n\n'
        f"Baseline MRR: {baseline['MRR']:.5f}; frozen v1 MRR: {frozen_v1['MRR']:.5f}; "
        f"grouped v2 MRR: {cv['MRR']:.5f}.\n\n"
        f"Baseline Hits@10: {baseline['Hits@10']:.4f}; frozen v1: {frozen_v1['Hits@10']:.4f}; "
        f"grouped v2: {cv['Hits@10']:.4f}.\n\n"
        'The IDF signal downweights genes associated with many diseases in the training graph. '
        'This does not imply stronger clinical evidence.\n\n'
        '**This is iterative validation research, not an independent test.** '
        'The baseline ensemble was chosen with the same validation data. '
        'No existing prediction exports were modified.\n', encoding='utf-8')
    print('BASELINE:', baseline)
    print('FROZEN V1:', frozen_v1)
    print('V2 GROUPED:', cv)
    print('Output:', out)
    print('Original models and website exports unchanged. Test split not accessed.')
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--split', default='validation', choices=['validation'])
    p.add_argument('--device', default='cpu')
    p.add_argument('--processed-dir')
    p.add_argument('--output-dir')
    p.add_argument('--folds', type=int, default=5)
    p.add_argument('--seed', type=int, default=42)
    return run(p.parse_args(argv))


if __name__ == '__main__':
    main()
