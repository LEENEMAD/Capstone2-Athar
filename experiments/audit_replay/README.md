# Phase 5 audit replay

Read-only replays of the deterministic post-judgment safeguards against the
claims from the **first** manual audit (60 claims the verifier had accepted).
The scripts live in [`tools/audit_replay/`](../../tools/audit_replay/); the
method and results are written up in
[`docs/reports/Phase5_Audit_Replay_v1.md`](../../docs/reports/Phase5_Audit_Replay_v1.md)
and [`docs/reports/Phase5_Audit_Replay_v2.md`](../../docs/reports/Phase5_Audit_Replay_v2.md).

| Folder | Contents |
| --- | --- |
| `input_first_audit/` | Snapshot of the first-audit sample, evidence and result used as replay input |
| `v1/` | Output of `athar_audit_replay.py` |
| `v2_20261201_123218/` | Output of `athar_audit_replay_v2.py` (narrow quote/drug check) |
| `v3/` | Output of `athar_audit_replay_v3.py` (endpoint-to-quote check) |

The authoritative audits (first and second, clinician-reviewed) are in
[`experiments/phase5/audit/`](../phase5/audit/README.md).

Run from the repository root, for example:

```bash
python tools/audit_replay/athar_audit_replay_v3.py --audit experiments/audit_replay/input_first_audit/audit_sample.csv
```
