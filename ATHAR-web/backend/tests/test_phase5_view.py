import json
import tempfile
from pathlib import Path

from app.athar_repository import AtharRepository


def test_phase5_record_is_merged_into_candidate_detail():
    repo = AtharRepository()
    cid = repo.ranked_candidates("EFO_0000514", 1)[0]["id"]
    record = {
        "candidate_id": cid, "status": "ok", "explanation": "Drug X inhibits G.",
        "claims": [{"id": "C1", "type": "drug_gene", "text": "Drug X inhibits G.", "status": "supported",
                    "evidence": ["G1"], "reason": "graph",
                    "literature_check": {"verdict": "not_checked", "pmid": None, "quote": ""}}],
        "literature": [{"id": "P1", "pmid": "1", "title": "T", "journal": "J", "year": 2020,
                        "url": "https://pubmed.ncbi.nlm.nih.gov/1/"}],
        "confidence": {"level": "High", "points": 4, "support_ratio": 1.0, "components": {"tier": 2}},
        "literature_evidence": "supported",
        "notes": [], "meta": {"provider": "anthropic", "model": "m"},
    }
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "athar_phase5.json"
        path.write_text(json.dumps([record]), encoding="utf-8")
        repo = AtharRepository(phase5_path=path)
    detail = repo.candidate_detail(cid)
    assert detail["explanation"] == "Drug X inhibits G."
    assert detail["claims"][0]["status"] == "supported" and detail["claims"][0]["quote"] is None
    assert detail["literature"][0]["source"] == "J"
    assert detail["confidence"]["level"] == "High"
    assert repo.ranked_candidates("EFO_0000514", 1)[0]["confidence_level"] == "High"
    assert detail["literature_evidence"] == "supported"
    assert repo.ranked_candidates("EFO_0000514", 1)[0]["literature_evidence"] == "supported"


def test_without_phase5_output_fields_stay_empty():
    with tempfile.TemporaryDirectory() as tmp:
        repo = AtharRepository(phase5_path=Path(tmp) / "missing.json")
    cid = repo.ranked_candidates("EFO_0000514", 1)[0]["id"]
    detail = repo.candidate_detail(cid)
    assert detail["claims"] == [] and detail["confidence"] is None
