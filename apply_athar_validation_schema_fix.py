"""Safe, narrow fix for ATHAR validation query schema mismatch.
Run from ATHAR repo root: python apply_athar_validation_schema_fix.py
"""
from pathlib import Path
import shutil

source = Path("src/models/evidence_validation.py")
tests = Path("tests/test_evidence_validation.py")
if not source.is_file() or not tests.is_file():
    raise SystemExit("Run this script from the ATHAR project root.")

old = '    required = {"drug_id", "disease_id"}\n    if not required.issubset(evaluation.queries.columns):\n        raise ValueError(f"Need {required} columns to certify no direct held-out edges; "\n                         f"found {evaluation.queries.columns}")\n    train = _np(graph.triples)\n    targets = train[train[:, 1] == graph.target_relation_index]\n    training_pairs = set(map(tuple, targets[:, (0, 2)].tolist()))\n    queries = evaluation.queries.select("drug_id", "disease_id").iter_rows()\n    unseen = []\n    for drug_id, disease_id in queries:\n        d = graph.entity_to_index.get(f"DRUG::{drug_id}")\n        z = graph.entity_to_index.get(f"DISEASE::{disease_id}")\n        if d is not None and z is not None and (d, z) in training_pairs:\n            unseen.append((drug_id, disease_id))\n'
new = '    # ATHAR\'s frozen validation schema uses true_drug_* columns, not drug_id.\n    # Compare the exact entity identifiers, avoiding assumptions about prefixes.\n    required = {"true_drug_entity_id", "disease_entity_id"}\n    if not required.issubset(evaluation.queries.columns):\n        raise ValueError(f"Need {required} columns to certify no direct held-out edges; "\n                         f"found {evaluation.queries.columns}")\n    train = _np(graph.triples)\n    targets = train[train[:, 1] == graph.target_relation_index]\n    training_pairs = set(map(tuple, targets[:, (0, 2)].tolist()))\n    queries = evaluation.queries.select("true_drug_entity_id", "disease_entity_id").iter_rows()\n    unseen = []\n    for drug_entity_id, disease_entity_id in queries:\n        d = graph.entity_to_index.get(drug_entity_id)\n        z = graph.entity_to_index.get(disease_entity_id)\n        if d is None or z is None:\n            raise ValueError("Cannot certify held-out separation: validation query "\n                             f"entity missing from graph: {drug_entity_id}, {disease_entity_id}")\n        if (d, z) in training_pairs:\n            unseen.append((drug_entity_id, disease_entity_id))\n'
changes = [
    (source, [
        (old, new),
        ('evaluation.queries["drug_id"]', 'evaluation.queries["true_drug_id"]'),
    ]),
    (tests, [
        ('columns = ["drug_id", "disease_id"]',
         'columns = ["true_drug_entity_id", "disease_entity_id"]'),
        ('yield ("A", "D")', 'yield ("DRUG::A", "DISEASE::D")'),
    ]),
]
# Validate EVERY match before writing either file.
updates = []
for path, rules in changes:
    content = path.read_text(encoding="utf-8")
    revised = content
    for before, after in rules:
        if revised.count(before) != 1:
            raise SystemExit(f"Expected exactly one matching block in {path}: {before[:80]!r}. "
                             "No files were modified.")
        revised = revised.replace(before, after)
    updates.append((path, revised))

for path, revised in updates:
    backup = path.with_suffix(path.suffix + ".before_schema_fix.bak")
    if backup.exists():
        raise SystemExit(f"Backup already exists: {backup}. Move it before rerunning. No files changed.")

for path, revised in updates:
    backup = path.with_suffix(path.suffix + ".before_schema_fix.bak")
    shutil.copy2(path, backup)
    path.write_text(revised, encoding="utf-8")
    print("Updated:", path, "(backup:", backup, ")")

print("Fixed validation schema and CSV true-drug identifier. No model results changed.")
