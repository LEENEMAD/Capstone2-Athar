from pathlib import Path
import json

import numpy as np
import polars as pl


def calculate_filtered_rank(
    scores,
    target_index,
    filtered_indices,
):
    """
    Calculate filtered rank using average-rank tie handling.

    Higher score = better prediction.

    Parameters
    ----------
    scores:
        1D numpy array containing one score per candidate drug.

    target_index:
        Index of the correct drug.

    filtered_indices:
        Candidate indices representing other known positive
        INDICATION drugs for the same disease.

    Returns
    -------
    float
        Filtered rank of the target drug.
    """

    working_scores = scores.copy()

    # ---------------------------------------------
    # Remove other known positives from competition
    # ---------------------------------------------

    if filtered_indices:

        filtered_indices = np.asarray(
            filtered_indices,
            dtype=np.int64
        )

        working_scores[
            filtered_indices
        ] = -np.inf

    # Make absolutely sure the current target
    # remains available.
    target_score = scores[target_index]

    working_scores[target_index] = target_score

    # ---------------------------------------------
    # Average-rank tie handling
    # ---------------------------------------------

    greater_count = np.sum(
        working_scores > target_score
    )

    equal_count = np.sum(
        working_scores == target_score
    )

    # Average position occupied by tied candidates.
    rank = (
        1.0
        + greater_count
        + (equal_count - 1) / 2.0
    )

    return float(rank)


def calculate_metrics(ranks):
    """
    Calculate ATHAR ranking metrics.
    """

    ranks = np.asarray(
        ranks,
        dtype=np.float64
    )

    if len(ranks) == 0:
        raise ValueError(
            "No ranks were provided."
        )

    metrics = {
        "queries": int(len(ranks)),

        "MRR": float(
            np.mean(1.0 / ranks)
        ),

        "Hits@1": float(
            np.mean(ranks <= 1)
        ),

        "Hits@3": float(
            np.mean(ranks <= 3)
        ),

        "Hits@10": float(
            np.mean(ranks <= 10)
        ),

        "MeanRank": float(
            np.mean(ranks)
        ),

        "MedianRank": float(
            np.median(ranks)
        ),
    }

    return metrics


def evaluate_score_matrix(
    score_matrix,
    queries,
    candidate_drugs,
    known_indications,
):
    """
    Evaluate model scores using ATHAR's filtered
    drug-ranking protocol.

    score_matrix shape:
        number_of_queries x number_of_candidate_drugs
    """

    # =================================================
    # Validation
    # =================================================

    expected_shape = (
        queries.height,
        candidate_drugs.height,
    )

    if score_matrix.shape != expected_shape:

        raise ValueError(
            f"Score matrix has shape "
            f"{score_matrix.shape}, "
            f"expected {expected_shape}."
        )

    # =================================================
    # Candidate lookup
    # =================================================

    candidate_ids = (
        candidate_drugs[
            "drug_id"
        ].to_list()
    )

    drug_to_index = {
        drug_id: index
        for index, drug_id
        in enumerate(candidate_ids)
    }

    # =================================================
    # Known positives by disease
    # =================================================

    known_positive_map = {}

    for row in (
        known_indications
        .group_by("disease_id")
        .agg(
            pl.col("drug_id")
        )
        .iter_rows(named=True)
    ):

        known_positive_map[
            row["disease_id"]
        ] = set(
            row["drug_id"]
        )

    # =================================================
    # Evaluate every query
    # =================================================

    ranks = []
    result_rows = []

    for query_index, query in enumerate(
        queries.iter_rows(named=True)
    ):

        target_drug = query[
            "true_drug_id"
        ]

        disease_id = query[
            "disease_id"
        ]

        if (
            target_drug
            not in drug_to_index
        ):

            raise ValueError(
                f"Target drug {target_drug} "
                f"is not in candidate set."
            )

        target_index = (
            drug_to_index[
                target_drug
            ]
        )

        # ---------------------------------------------
        # Other correct drugs for this disease
        # ---------------------------------------------

        known_positives = (
            known_positive_map.get(
                disease_id,
                set()
            )
        )

        filtered_indices = []

        for drug_id in known_positives:

            # Never filter the target itself.
            if drug_id == target_drug:
                continue

            # Only candidate drugs matter.
            if drug_id in drug_to_index:

                filtered_indices.append(
                    drug_to_index[
                        drug_id
                    ]
                )

        # ---------------------------------------------
        # Rank target
        # ---------------------------------------------

        rank = calculate_filtered_rank(
            scores=score_matrix[
                query_index
            ],
            target_index=target_index,
            filtered_indices=filtered_indices,
        )

        ranks.append(rank)

        result_rows.append(
            {
                "query_index":
                    query_index,

                "true_drug_id":
                    target_drug,

                "drug_name":
                    query["drug_name"],

                "disease_id":
                    disease_id,

                "disease_name":
                    query["disease_name"],

                "filtered_rank":
                    rank,

                "known_positive_drugs":
                    query[
                        "known_positive_drugs"
                    ],

                "filtered_candidates":
                    len(
                        filtered_indices
                    ),
            }
        )

    metrics = calculate_metrics(
        ranks
    )

    results = pl.DataFrame(
        result_rows
    )

    return metrics, results


def run_self_test():
    """
    Small deterministic test proving that filtering
    and tie handling work correctly.
    """

    print(
        "ATHAR - Ranking Metric Self-Test"
    )

    print(
        "--------------------------------"
    )

    # Four candidate drugs:
    #
    # A, B, C, D
    #
    # Disease X:
    # A is target
    # B is another known positive
    #
    # Scores:
    # B = 0.9
    # C = 0.8
    # A = 0.7
    # D = 0.6
    #
    # Before filtering:
    # A rank = 3
    #
    # After removing B:
    # A rank = 2

    scores = np.array(
        [
            0.7,
            0.9,
            0.8,
            0.6,
        ],
        dtype=np.float32
    )

    rank = calculate_filtered_rank(
        scores=scores,
        target_index=0,
        filtered_indices=[1],
    )

    print(
        f"\nFiltering test rank: "
        f"{rank}"
    )

    assert rank == 2.0

    # ---------------------------------------------
    # Tie test
    #
    # A = target score 0.8
    # B = score 0.9
    # C = score 0.8
    #
    # A and C occupy ranks 2 and 3.
    # Average rank = 2.5
    # ---------------------------------------------

    tie_scores = np.array(
        [
            0.8,
            0.9,
            0.8,
            0.1,
        ],
        dtype=np.float32
    )

    tie_rank = calculate_filtered_rank(
        scores=tie_scores,
        target_index=0,
        filtered_indices=[],
    )

    print(
        f"Tie test rank: "
        f"{tie_rank}"
    )

    assert tie_rank == 2.5

    # ---------------------------------------------
    # Metric test
    # ---------------------------------------------

    test_ranks = np.array(
        [
            1.0,
            2.0,
            4.0,
            10.0,
        ]
    )

    metrics = calculate_metrics(
        test_ranks
    )

    print(
        "\nMetric test:"
    )

    for name, value in metrics.items():

        print(
            f"{name}: {value}"
        )

    expected_mrr = (
        1
        + 1 / 2
        + 1 / 4
        + 1 / 10
    ) / 4

    assert np.isclose(
        metrics["MRR"],
        expected_mrr
    )

    assert np.isclose(
        metrics["Hits@1"],
        0.25
    )

    assert np.isclose(
        metrics["Hits@3"],
        0.50
    )

    assert np.isclose(
        metrics["Hits@10"],
        1.00
    )

    print(
        "\nFINAL RESULT"
    )

    print(
        "------------"
    )

    print(
        "PASS - Filtered ranking metrics "
        "are working correctly."
    )


if __name__ == "__main__":
    run_self_test()