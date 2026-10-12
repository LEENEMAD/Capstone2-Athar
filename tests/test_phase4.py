
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPLANATIONS_DIR = ROOT / "experiments/explanations"

JSON_FILE = EXPLANATIONS_DIR / "athar_explanations.json"
SUMMARY_FILE = EXPLANATIONS_DIR / "all_50_diseases_summary.csv"
PATHS_FILE = EXPLANATIONS_DIR / "all_50_diseases_enriched_paths.csv"


class TestPhase4(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        with JSON_FILE.open("r", encoding="utf-8") as file:
            cls.data = json.load(file)

    def test_total_candidates(self):
        self.assertEqual(len(self.data), 500)

    def test_unique_pairs(self):
        pairs = [
            (item["disease_id"], item["drug_id"])
            for item in self.data
        ]
        self.assertEqual(len(pairs), len(set(pairs)))

    def test_disease_coverage(self):
        diseases = {
            item["disease_id"]
            for item in self.data
        }
        self.assertEqual(len(diseases), 50)

    def test_path_counts(self):
        for item in self.data:
            self.assertEqual(
                item["shared_gene_paths"],
                len(item["evidence"])
            )

    def test_total_paths(self):
        total = sum(
            len(item["evidence"])
            for item in self.data
        )
        self.assertEqual(total, 1804)

    def test_candidates_with_paths(self):
        count = sum(
            bool(item["evidence"])
            for item in self.data
        )
        self.assertEqual(count, 364)

    def test_no_path_candidates(self):
        no_path = [
            item for item in self.data
            if item["shared_gene_paths"] == 0
        ]
        self.assertEqual(len(no_path), 136)

        for item in no_path:
            self.assertEqual(item["evidence"], [])

    def test_required_evidence_fields(self):
        required = {
            "gene_id",
            "gene_symbol",
            "drug_gene_relation",
            "disease_gene_relation",
            "disease_gene_evidence_score",
            "disease_gene_evidence_count",
            "relation_conflict"
        }

        for item in self.data:
            for evidence in item["evidence"]:
                self.assertTrue(
                    required.issubset(evidence.keys())
                )

    def test_output_files_exist(self):
        self.assertTrue(JSON_FILE.is_file())
        self.assertTrue(SUMMARY_FILE.is_file())
        self.assertTrue(PATHS_FILE.is_file())


    def test_training_indications(self):
        for item in self.data:
            self.assertIn("training_indications", item)
            self.assertIsInstance(item["training_indications"], int)
            self.assertGreaterEqual(item["training_indications"], 0)

    def test_low_indication_warnings(self):
        warnings = [
            item for item in self.data
            if item["indication_history_warning"] is not None
        ]

        self.assertEqual(len(warnings), 1)

        for item in self.data:
            if item["training_indications"] <= 2:
                self.assertIsNotNone(
                    item["indication_history_warning"]
                )
            else:
                self.assertIsNone(
                    item["indication_history_warning"]
                )

    def test_scientific_limitations(self):
        for item in self.data:
            limitation = item["limitation"]

            self.assertIn(
                "not calibrated probabilities",
                limitation
            )
            self.assertIn(
                "not proof of clinical effectiveness",
                limitation
            )

    def test_duplicate_form_flags(self):
        flagged = [
            item for item in self.data
            if item["possible_duplicate_form"]
        ]

        self.assertEqual(len(flagged), 18)

        for item in self.data:
            if item["possible_duplicate_form"]:
                self.assertIsNotNone(
                    item["duplicate_review_warning"]
                )
            else:
                self.assertIsNone(
                    item["duplicate_review_warning"]
                )

    def test_all_reports_exist(self):
        report_dir = EXPLANATIONS_DIR / "reports"

        for item in self.data:
            filename = (
                f"{item['disease_id']}_"
                f"{item['drug_id']}.txt"
            )

            self.assertTrue(
                (report_dir / filename).is_file(),
                f"Missing report: {filename}"
            )

        self.assertEqual(
            len(list(report_dir.glob("*.txt"))),
            500
        )

    def test_report_warning_consistency(self):
        report_dir = EXPLANATIONS_DIR / "reports"

        for item in self.data:
            filename = (
                f"{item['disease_id']}_"
                f"{item['drug_id']}.txt"
            )

            report = (
                report_dir / filename
            ).read_text(encoding="utf-8")

            if item["indication_history_warning"]:
                self.assertIn(
                    item["indication_history_warning"],
                    report
                )

            if item["duplicate_review_warning"]:
                self.assertIn(
                    item["duplicate_review_warning"],
                    report
                )

            self.assertIn(
                f"Training indications: {item['training_indications']}",
                report
            )


if __name__ == "__main__":
    unittest.main()
