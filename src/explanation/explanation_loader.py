
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

EXPLANATIONS_FILE = (
    ROOT
    / "experiments/explanations/athar_explanations.json"
)


class ExplanationLoader:

    def __init__(self):
        with EXPLANATIONS_FILE.open(
            "r", encoding="utf-8"
        ) as file:
            self.explanations = json.load(file)

        # Create a lookup index for fast retrieval
        self.lookup = {
            (item["disease_id"], item["drug_id"]): item
            for item in self.explanations
        }

    def get_explanation(self, disease_id, drug_id):
        return self.lookup.get((disease_id, drug_id))

    def get_disease_candidates(self, disease_id):
        candidates = [
            item for item in self.explanations
            if item["disease_id"] == disease_id
        ]

        return sorted(
            candidates,
            key=lambda item: item["prediction_rank"]
        )

    def get_available_diseases(self):
        diseases = {
            item["disease_id"]: item["disease_name"]
            for item in self.explanations
        }

        return [
            {"disease_id": disease_id, "disease_name": name}
            for disease_id, name in sorted(
                diseases.items(),
                key=lambda x: x[1].lower()
            )
        ]


if __name__ == "__main__":
    loader = ExplanationLoader()

    diseases = loader.get_available_diseases()

    candidates = loader.get_disease_candidates(
        "EFO_0000514"
    )

    explanation = loader.get_explanation(
        "EFO_0000514",
        "CHEMBL2103868"
    )

    print("ATHAR - Explanation Loader")
    print("--------------------------")
    print(f"Available diseases: {len(diseases)}")
    print(f"Germ cell tumor candidates: {len(candidates)}")
    print(f"Retrieved drug: {explanation['drug_name']}")
    print(f"Shared genes: {explanation['shared_gene_paths']}")

    # Test a candidate with no shared-gene paths
    no_path_candidate = next(
        (
            item for item in loader.explanations
            if item["shared_gene_paths"] == 0
        ),
        None
    )

    if no_path_candidate:
        result = loader.get_explanation(
            no_path_candidate["disease_id"],
            no_path_candidate["drug_id"]
        )

        print("\nNo-path candidate test")
        print("----------------------")
        print(f"Drug: {result['drug_name']}")
        print(f"Disease: {result['disease_name']}")
        print(f"Shared-gene paths: {result['shared_gene_paths']}")
        print(f"Evidence list: {result['evidence']}")
        print("Retrieval successful:", result is not None)
