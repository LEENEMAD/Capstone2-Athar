"""Small synthetic whole-project checks; do not require research files."""
import importlib.util
import json
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1] / 'tools' / 'athar_release_check.py'
spec = importlib.util.spec_from_file_location('athar_release_check', MODULE)
audit_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit_module)


def save(root, path, value):
    target = root/path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(value), encoding='utf-8')


def build_tree(root):
    p4 = [{'disease_id': 'EFO_0000094', 'drug_id': 'CHEMBL1',
           'prediction_rank': 1, 'model_score': 0.2}]
    src = {'candidate_id': 'EFO_0000094__CHEMBL1', 'status': 'ok',
           'claims': [{'id': 'C1', 'status': 'supported', 'text': 'Graph fact.'},
                      {'id': 'C2', 'status': 'partially_supported', 'text': 'Uncertain.'}],
           'flagged_claims': ['C2'], 'explanation': 'Graph fact. Uncertain.',
           'literature': [], 'confidence': {'level': 'Low'}}
    pub = {**src, 'explanation': 'Graph fact.'}
    save(root, 'experiments/explanations/athar_explanations.json', p4)
    save(root, 'ATHAR-web/backend/data/athar_explanations.json', p4)
    save(root, 'experiments/phase5/athar_phase5.json', [src])
    save(root, 'ATHAR-web/backend/data/athar_phase5.json', [pub])
    for name in ('experiments/blends/rankings/selected_diseases.csv',
                 'ATHAR-web/backend/data/selected_diseases.csv'):
        f = root/name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text('disease_id\nEFO_0000094\n')
    return src


def test_research_explanation_may_be_legacy_but_published_must_be_supported_only(tmp_path):
    build_tree(tmp_path)
    report = audit_module.audit(tmp_path)
    assert report['passed_structural_checks']
    assert report['metrics']['phase5_completed'] == 1


def test_published_partially_supported_sentence_is_error(tmp_path):
    src = build_tree(tmp_path)
    save(tmp_path, 'ATHAR-web/backend/data/athar_phase5.json', [src])
    report = audit_module.audit(tmp_path)
    assert not report['passed_structural_checks']
    assert any('not supported-only' in e for e in report['errors'])


def test_require_full_phase5_reports_missing_candidates(tmp_path):
    build_tree(tmp_path)
    phase4_path = tmp_path/'experiments/explanations/athar_explanations.json'
    p4 = json.loads(phase4_path.read_text())
    p4.append({'disease_id': 'EFO_0000094', 'drug_id': 'CHEMBL2',
               'prediction_rank': 2, 'model_score': 0.1})
    save(tmp_path, 'experiments/explanations/athar_explanations.json', p4)
    save(tmp_path, 'ATHAR-web/backend/data/athar_explanations.json', p4)
    report = audit_module.audit(tmp_path, require_full_phase5=True)
    assert report['metrics']['phase5_missing_or_unfinished'] == 1
    assert any('require-full-phase5' in e for e in report['errors'])
