
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[2]

OUTPUT_DIR = ROOT / "experiments/explanations"
JSON_FILE = OUTPUT_DIR / "athar_explanations.json"
REPORT_DIR = OUTPUT_DIR / "reports"


def load_explanations():
    with JSON_FILE.open("r", encoding="utf-8") as file:
        return json.load(file)


def generate_explanation(candidate):
    lines = [
        "ATHAR - Drug Repurposing Explanation",
        "==================================",
        "",
        f"Drug: {candidate['drug_name']}",
        f"Drug ID: {candidate['drug_id']}",
        f"Disease: {candidate['disease_name']}",
        f"Disease ID: {candidate['disease_id']}",
        "",
        "Prediction information:",
        f"Prediction rank: {candidate['prediction_rank']}",
        f"Model score (final blend): {candidate['model_score']:.6f}",
        f"Validation confidence tier: {candidate['confidence_tier']}",
        f"Training indications: {candidate['training_indications']}",
        "",
        "Prediction interpretation:",
        (
            "The prediction rank shows the drug's position "
            "among the candidate drugs for this disease."
        ),
        (
            "The model score is a ranking score, not a "
            "probability of clinical effectiveness. "
            "Scores should only be compared within "
            "the same disease ranking."
        ),
        (
            "The confidence tier reflects the model's "
            "validation performance for this disease, "
            "not the clinical reliability of this drug."
        ),
    ]

    warning = candidate.get("indication_history_warning")

    if warning:
        lines.extend([
            "",
            "Training indication warning:",
            warning
        ])

    duplicate_warning = candidate.get(
        "duplicate_review_warning"
    )

    if duplicate_warning:
        lines.extend([
            "",
            "Possible duplicate drug-form warning:",
            duplicate_warning
        ])


    evidence = candidate["evidence"]

    lines.extend([
        "",
        "Biological evidence:",
        f"Shared-gene paths: {len(evidence)}",
        "",
        "Supporting biological connections:"
    ])

    if not evidence:
        lines.append(
            "No shared-gene paths were found in the "
            "selected knowledge graph. This does not "
            "establish that the candidate has no "
            "biological relationship with the disease."
        )

    else:
        for index, path in enumerate(evidence, start=1):

            drug_relation = path[
                "drug_gene_relation"
            ].split("::")[-1]

            disease_relation = path[
                "disease_gene_relation"
            ].split("::")[-1]

            lines.extend([
                "",
                f"Path {index}:",
                f"Gene: {path['gene_symbol']}",
                f"Gene ID: {path['gene_id']}",
                f"Gene name: {path['gene_name']}",
                f"Drug-gene relationship: {drug_relation}",
                f"Disease-gene relationship: {disease_relation}",
                (
                    "Disease-gene evidence score: "
                    f"{path['disease_gene_evidence_score']:.6f}"
                ),
                (
                    "Disease-gene evidence count: "
                    f"{path['disease_gene_evidence_count']}"
                ),
                (
                    "Recorded relationship conflict: "
                    f"{path['relation_conflict']}"
                )
            ])

            mechanisms = path.get("mechanisms_of_action")

            if mechanisms:
                lines.append(
                    "Mechanism-of-action metadata: "
                    + json.dumps(
                        mechanisms,
                        ensure_ascii=False,
                        default=str
                    )
                )

            drug_sources = path.get("drug_direct_sources")

            if drug_sources:
                lines.append(
                    "Drug-gene direct sources: "
                    + json.dumps(
                        drug_sources,
                        ensure_ascii=False,
                        default=str
                    )
                )

            disease_sources = path.get("disease_direct_sources")

            if disease_sources:
                lines.append(
                    "Disease-gene direct sources: "
                    + json.dumps(
                        disease_sources,
                        ensure_ascii=False,
                        default=str
                    )
                )

    lines.extend([
        "",
        "Scientific limitations:",
        candidate["limitation"],
        "",
        (
            "Disease-gene evidence scores and counts "
            "describe source evidence, not the probability "
            "that the predicted treatment will work."
        ),
        (
            "These predictions are research hypotheses "
            "that require further biological and "
            "literature-based validation. They are not "
            "clinical treatment recommendations."
        )
    ])

    return "\n".join(lines)


def main():
    explanations = load_explanations()

    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    generated = 0

    for candidate in explanations:

        explanation = generate_explanation(candidate)

        report_file = (
            REPORT_DIR
            / f"{candidate['disease_id']}_{candidate['drug_id']}.txt"
        )

        report_file.write_text(
            explanation,
            encoding="utf-8"
        )

        generated += 1

    print("ATHAR - Phase 4 Explanation Reports")
    print("-----------------------------------")
    print(f"Reports generated: {generated}")
    print(
        "Diseases covered:",
        len(set(x["disease_id"] for x in explanations))
    )
    print(
        "Low-indication warnings included:",
        sum(
            x.get("indication_history_warning") is not None
            for x in explanations
        )
    )

    print(
        "Possible duplicate-form warnings included:",
        sum(
            x.get("possible_duplicate_form", False)
            for x in explanations
        )
    )

    print(f"Reports saved to: {REPORT_DIR}")


if __name__ == "__main__":
    main()
