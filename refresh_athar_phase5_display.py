"""Refresh ATHAR's website-facing Phase 5 *explanation text* without rerunning models.

Default: preview only. `--apply` backs up the existing web export, creates a
separate derived export and atomically installs it as the web copy.

Does not revalidate claims, modify model scores/confidence, or change research
outputs. A 'supported' status is an automated validator result, not proof.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "experiments/phase5/athar_phase5.json"
WEB = ROOT / "ATHAR-web/backend/data/athar_phase5.json"
DERIVED = ROOT / "experiments/phase5/derived_exports/athar_phase5_supported_only.json"
POLICY = "supported_only_display_v1"


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_records(path: Path) -> list[dict]:
    records = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(records, list) or not all(isinstance(r, dict) for r in records):
        raise ValueError(f"Expected list of Phase 5 records: {path}")
    ids = [r.get("candidate_id") for r in records]
    if not all(isinstance(i, str) and i for i in ids) or len(ids) != len(set(ids)):
        raise ValueError(f"Missing or duplicated candidate_id in {path}")
    return records


def transform(records: list[dict]) -> tuple[list[dict], dict]:
    modified = copy.deepcopy(records)
    stats = {"records": len(records), "ok_records": 0, "changed_explanations": 0,
             "newly_empty_explanations": 0, "partially_supported_claims": 0,
             "flagged_claims": 0}
    for r in modified:
        if r.get("status") != "ok":
            continue
        stats["ok_records"] += 1
        claims = r.get("claims") or []
        if not isinstance(claims, list):
            raise ValueError(f"Invalid claims for {r['candidate_id']}")
        if not all(isinstance(c, dict) and isinstance(c.get("status"), str)
                   and isinstance(c.get("id"), str) and isinstance(c.get("text"), str)
                   for c in claims):
            raise ValueError(f"Malformed claim for {r['candidate_id']}")
        supported = [c for c in claims if c["status"] == "supported"]
        new_text = " ".join(c["text"] for c in supported) or None
        old_text = r.get("explanation")
        if old_text != new_text:
            stats["changed_explanations"] += 1
            if old_text and not new_text:
                stats["newly_empty_explanations"] += 1
        stats["partially_supported_claims"] += sum(c["status"] == "partially_supported" for c in claims)
        flagged = [c["id"] for c in claims if c["status"] != "supported"]
        stats["flagged_claims"] += len(flagged)
        r["explanation"] = new_text
        r["flagged_claims"] = flagged
        # Provenance of the display policy, not a new scientific validation run.
        r.setdefault("meta", {})["explanation_policy"] = POLICY
    return modified, stats


def write_atomic(path: Path, data: list[dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=path.parent, prefix=".athar_tmp_",
                                         suffix=".json", encoding="utf-8", delete=False) as f:
            temp_path = Path(f.name)
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
        load_records(temp_path)  # Validate the complete JSON before replacing anything.
        os.replace(temp_path, path)
    finally:
        if temp_path and temp_path.exists():
            temp_path.unlink()


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--apply", action="store_true", help="Back up and update the web Phase 5 export")
    args = p.parse_args(argv)
    if not SOURCE.exists() or not WEB.exists():
        print(f"Missing input. Expected both:\n  {SOURCE}\n  {WEB}", file=sys.stderr)
        return 2
    original = load_records(SOURCE)
    web_current = load_records(WEB)
    original_ids = [r["candidate_id"] for r in original]
    if original_ids != [r["candidate_id"] for r in web_current]:
        print("STOP: website Phase 5 candidate IDs differ from research source; not overwriting.", file=sys.stderr)
        return 2
    transformed, stats = transform(original)
    print("ATHAR supported-only explanation export")
    for k, v in stats.items():
        print(f"{k}: {v}")
    print("Research source: " + str(SOURCE))
    print("Website export:  " + str(WEB))
    print("Original research results and audit will not be changed.")
    print("This is NOT revalidation; previously accepted wrong claims can remain.")
    if not args.apply:
        print("PREVIEW ONLY: no files modified. Run with --apply to update website copy.")
        return 0
    # Fail safely if website data differ for reasons other than a prior application
    # of this exact policy. Never clobber teammate or newer export changes.
    if web_current != original and web_current != transformed:
        print("STOP: website export differs from both the research source and this derived export.\n"
              "Please review those differences before replacing it.", file=sys.stderr)
        return 2
    if web_current == transformed:
        print("Already applied: website export matches this derived policy.")
        return 0
    backups = WEB.parent / "backups"
    backups.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup = backups / f"athar_phase5_before_supported_only_{stamp}.json"
    shutil.copy2(WEB, backup)
    if digest(backup) != digest(WEB):
        raise RuntimeError("Backup verification failed. No website file changed.")
    write_atomic(DERIVED, transformed)
    write_atomic(WEB, transformed)
    print("BACKUP:  " + str(backup))
    print("DERIVED: " + str(DERIVED))
    print("UPDATED: " + str(WEB))
    print("Restart the FastAPI backend to reload cached repository data.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError, RuntimeError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        raise SystemExit(1)
