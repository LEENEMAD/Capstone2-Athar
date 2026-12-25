import csv
import json
from pathlib import Path

import pytest
from src.models.evidence_rerank import graph_features, rerank, summarize, write_outputs


def candidate(drug, rank, model_score, relation=None, gene="X", assoc=0.75,
              disease="EFO_0000001", duplicate=False):
    edge = [] if relation is None else [{
        "gene_symbol": gene, "drug_gene_relation": f"DRUG_GENE::{relation}",
        "disease_gene_evidence_score": assoc,
        "disease_gene_evidence_count": 20,
    }]
    return {"disease_id": disease, "disease_name": "example", "drug_id": drug,
            "drug_name": drug, "prediction_rank": rank, "model_score": model_score,
            "shared_gene_paths": len(edge), "possible_duplicate_form": duplicate,
            "evidence": edge}


def test_model_only_weight_preserves_rank_unless_duplicate_penalty():
    data = [candidate("A", 1, 3), candidate("B", 2, 2), candidate("C", 3, 1)]
    rows = rerank(data, evidence_weight=0)
    assert [(r["drug_id"], r["priority_rank"]) for r in rows] == [("A", 1), ("B", 2), ("C", 3)]


def test_pharmacodynamic_has_more_support_than_transporter():
    assert graph_features(candidate("A", 1, 1, "INHIBITOR"))["graph_signal"] > \
           graph_features(candidate("B", 1, 1, "TRANSPORTER"))["graph_signal"]


def test_no_paths_is_neutral_not_fabricated():
    r = rerank([candidate("A", 1, 5)], evidence_weight=0.3)[0]
    assert r["graph_signal"] == 0
    assert "absence is not evidence" in r["evidence_note"]


def test_duplicate_gene_edges_do_not_inflate():
    original = candidate("A", 1, 3, "INHIBITOR")
    duplicate = dict(original)
    duplicate["evidence"] = original["evidence"] * 4
    assert graph_features(original)["graph_signal"] == graph_features(duplicate)["graph_signal"]


def test_two_distinct_gene_paths_can_help():
    base = candidate("A", 1, 3, "INHIBITOR")
    other = dict(base["evidence"][0], gene_symbol="Y")
    more = dict(base, evidence=base["evidence"] + [other])
    assert graph_features(more)["graph_signal"] > graph_features(base)["graph_signal"]


def test_rerank_only_within_disease():
    records = [candidate("A",1,3, disease="EFO_0000001"),
               candidate("B",1,7, disease="EFO_0000002")]
    rows = rerank(records)
    assert len(rows) == 2
    assert [r["priority_rank"] for r in rows] == [1,1]


def test_duplicate_candidates_refused():
    a = candidate("A",1,3)
    with pytest.raises(ValueError, match="Duplicate candidate"):
        rerank([a,a])


def test_invalid_weight_rejected():
    with pytest.raises(ValueError):
        rerank([candidate("A",1,1)], evidence_weight=1.2)


def test_phase5_fields_do_not_affect_result():
    orig = candidate("A",1,3,"INHIBITOR")
    changed = dict(orig, confidence={"level":"High"}, literature_evidence="supported", claims=[{"status":"supported"}])
    assert rerank([orig])[0]["priority_score"] == rerank([changed])[0]["priority_score"]


def test_reproducible_and_output_safe(tmp_path):
    inp = [candidate("A",1,2), candidate("B",2,1,"AGONIST")]
    rows = rerank(inp)
    assert rerank(inp) == rows
    csv_path, report_path, summary = write_outputs(rows, tmp_path / "new", 0.3)
    assert csv_path.exists() and report_path.exists()
    assert summary["diseases"] == 1
    with csv_path.open(newline="", encoding="utf-8") as f:
        assert len(list(csv.DictReader(f))) == 2


def test_evidence_can_promote_candidate_but_preserves_original_rank():
    # Near-identical model scores: a well-supported inhibitor path can
    # change research priority without changing the locked score or rank.
    rows = rerank([candidate("A", 1, 2.00, "TRANSPORTER", assoc=0.2),
                   candidate("B", 2, 1.99, "INHIBITOR", assoc=0.95)],
                  evidence_weight=0.65)
    assert [r["drug_id"] for r in rows] == ["B", "A"]
    assert rows[0]["original_rank"] == 2
    assert rows[0]["model_score"] == 1.99


def test_preserves_candidate_set_across_grouping():
    data = [candidate("A",1,1,disease="EFO_0000001"),
            candidate("B",2,0,disease="EFO_0000001"),
            candidate("C",1,8,disease="EFO_0000002")]
    rows = rerank(data)
    assert {(r["disease_id"],r["drug_id"]) for r in rows} == \
           {(r["disease_id"],r["drug_id"]) for r in data}
