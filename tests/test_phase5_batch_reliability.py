"""Regression tests for ATHAR Phase 5 batch resilience (no network/data needed)."""
import json
from pathlib import Path

import pytest

from src.phase5 import llm, pipeline, run


class FakeClient:
    name = 'fake'
    model = 'local'


def candidate(number):
    return {'disease_id': 'EFO_0000094', 'disease_name': 'Test disease',
            'drug_id': f'CHEMBL{number}', 'drug_name': f'Test drug {number}',
            'prediction_rank': number}


def _run_batch(monkeypatch, tmp_path, candidates, behavior, extra_args=None):
    monkeypatch.setattr(run, 'ROOT', tmp_path)
    monkeypatch.setattr(run, 'load_candidates', lambda _: candidates)
    monkeypatch.setattr(run, 'client_from_env', lambda: FakeClient())
    monkeypatch.setattr(run, 'PubMedClient', lambda **kwargs: object())
    monkeypatch.setattr(run, 'build_evidence_pack', lambda c: {
        'candidate_id': run.candidate_key(c), 'drug': {'base_name': c['drug_name']},
        'disease': {'name': c['disease_name']},
    })
    monkeypatch.setattr(run, 'retrieve_for_pack', lambda client, pack: [])
    monkeypatch.setattr(run, 'run_candidate', behavior)
    out = tmp_path / 'output'
    args = ['--all', '--out', str(out), '--input', str(tmp_path / 'input.json'),
            '--checkpoint-every', '1'] + (extra_args or [])
    run.main(args)
    return out


def _valid_record(c):
    return {'candidate_id': run.candidate_key(c), 'status': 'ok', 'claims': [],
            'confidence': {'level': 'Low'}, 'literature': [], 'quarantined_literature': []}


def test_one_timeout_does_not_stop_rest_of_batch(monkeypatch, tmp_path):
    a, b = candidate(1), candidate(2)

    def behavior(c, *args):
        if c['drug_id'] == a['drug_id']:
            raise TimeoutError('Ollama did not reply')
        return _valid_record(c)

    out = _run_batch(monkeypatch, tmp_path, [a, b], behavior)
    records = json.loads((out/'athar_phase5.json').read_text())
    manifest = json.loads((out/'run_manifest.json').read_text())
    failure = json.loads((out/'failures'/f'{run.candidate_key(a)}.json').read_text())
    assert [r['candidate_id'] for r in records] == [run.candidate_key(b)]
    assert manifest['selected_completed'] == 1
    assert manifest['selected_remaining'] == 1
    assert manifest['failures_this_run'] == {'TimeoutError': 1}
    assert failure['retryable'] is True
    assert not (out/'candidates'/f'{run.candidate_key(a)}.json').exists()


def test_overwrite_failure_preserves_original_success(monkeypatch, tmp_path):
    c = candidate(1)
    out = tmp_path/'output'
    p = out/'candidates'/f'{run.candidate_key(c)}.json'
    p.parent.mkdir(parents=True)
    original = _valid_record(c)
    p.write_text(json.dumps(original))

    def failing(*args):
        raise RuntimeError('model unavailable')

    _run_batch(monkeypatch, tmp_path, [c], failing, ['--overwrite'])
    assert json.loads(p.read_text()) == original
    assert json.loads((out/'run_manifest.json').read_text())['selection_complete'] is True


def test_timeout_does_not_double_generate(monkeypatch):
    calls = []

    class Slow:
        def complete_json(self, *args):
            calls.append(1)
            raise llm.LLMTimeoutError('request timed out')

    pack = {'drug': {'base_name': 'dasatinib', 'id': 'CHEMBL1', 'known_uses': 2},
            'disease': {'name': 'test disease', 'id': 'EFO_0000094'},
            'genes': [], 'rank': 1, 'total_shared_genes': 0, 'warnings': []}
    with pytest.raises(llm.LLMTimeoutError):
        pipeline.generate_claims(Slow(), pack, [], None, False)
    assert len(calls) == 1


def test_raw_timeout_is_identified(monkeypatch):
    def fail(*args, **kwargs):
        raise TimeoutError('read timed out')

    monkeypatch.setattr(llm.urllib.request, 'urlopen', fail)
    with pytest.raises(llm.LLMTimeoutError, match='timed out'):
        llm._post('http://127.0.0.1:11434/api/chat', {}, {'test': True}, timeout=1)
