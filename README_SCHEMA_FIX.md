# ATHAR Step 57: Validation query schema fix

Run from ATHAR root:

```cmd
python apply_athar_validation_schema_fix.py
python -m pytest tests\test_evidence_validation.py tests\test_evidence_validation_schema.py -q
python -m src.models.evidence_validation --device cpu
```

The patch updates only the evidence validation script and its original tests. It uses the actual validation table fields `true_drug_entity_id` and `disease_entity_id` for leakage checking, and `true_drug_id` in the CSV. Missing entity mappings now fail closed.

Backups: `*.before_schema_fix.bak`. Outputs and original rankings remain unchanged.
