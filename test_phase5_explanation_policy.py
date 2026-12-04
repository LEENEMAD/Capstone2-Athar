"""Step 48 regression tests: no partially supported claim in prose explanation.

No network, Ollama, or science re-evaluation needed; these tests isolate
explanation assembly after claim validation.
"""
from __future__ import annotations

from copy import deepcopy

import pytest

from src.phase5 import pipeline


def claim(cid, status, text):
    return {"id": cid, "type": "literature", "status": status,
            "text": text, "evidence": ["P1"], "reason": "fixture"}


def test_only_fully_supported_claims_are_joined():
    claims = [
        claim("C1", "supported", "A graph fact is recorded."),
        claim("C2", "partially_supported", "This drug cures the disease."),
        claim("C3", "unsupported", "A fabricated clinical result."),
        claim("C4", "supported", "An abstract reports a result."),
    ]
    assert pipeline.explanation_from_claims(claims) == (
        "A graph fact is recorded. An abstract reports a result."
    )
    assert len(claims) == 4  # original review records are preserved


def test_partial_only_explanation_is_absent():
    claims = [claim("C1", "partially_supported", "Plausible but not established.")]
    assert pipeline.explanation_from_claims(claims) is None


def test_unsupported_only_explanation_is_absent():
    claims = [claim("C1", "unsupported", "No evidence found.")]
    assert pipeline.explanation_from_claims(claims) is None


@pytest.mark.parametrize("statuses,expected_ids,expected_text,partial_count", [
    (["supported", "partially_supported", "unsupported"], ["C2", "C3"], "Claim 1.", 1),
    (["partially_supported", "partially_supported"], ["C1", "C2"], None, 2),
    (["supported", "supported"], [], "Claim 1. Claim 2.", 0),
])
def test_run_candidate_publishes_supported_only(monkeypatch, statuses, expected_ids,
                                                  expected_text, partial_count):
    pack = {"candidate_id": "D__X", "disease": {"id": "D", "name": "Condition"},
            "drug": {"id": "X", "base_name": "exampledrug"},
            "genes": [{"id": "G1", "symbol": "EXAMPLE"}]}
    reviewed = [claim(f"C{i}", status, f"Claim {i}.") for i, status in enumerate(statuses, 1)]
    monkeypatch.setattr(pipeline, 'build_evidence_pack', lambda candidate: pack)
    monkeypatch.setattr(pipeline, 'prepare_literature', lambda papers, defenses: ([], []))
    monkeypatch.setattr(pipeline, 'generate_claims', lambda *args, **kwargs: (reviewed, []))
    monkeypatch.setattr(pipeline, 'ensure_hypothesis', lambda claims, pack, notes: claims)
    monkeypatch.setattr(pipeline, 'validate_claims', lambda *args, **kwargs: deepcopy(reviewed))
    monkeypatch.setattr(pipeline, 'allowed_terms', lambda pack: set())
    monkeypatch.setattr(pipeline, 'confidence', lambda pack, checked: {"level": "Low"})
    monkeypatch.setattr(pipeline, 'literature_evidence', lambda checked: 'none_found')
    record = pipeline.run_candidate({}, llm=object(), papers=[], defenses=pipeline.Defenses.all_off())
    assert record['status'] == 'ok'
    assert record['explanation'] == expected_text
    assert record['flagged_claims'] == expected_ids
    assert record['claims'] == reviewed
    assert len([x for x in record['notes'] if 'Excluded ' in x]) == (1 if partial_count else 0)
