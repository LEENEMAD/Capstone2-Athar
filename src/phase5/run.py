"""ATHAR Phase 5 batch runner: resumable, auditable, fail-isolated.

Existing candidate records are preserved unless regeneration succeeds.
A single provider timeout or PubMed failure does not abort the other candidates.
The combined JSON and manifest are checkpointed after each configured batch.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from .evidence import PHASE4_JSON, ROOT, build_evidence_pack, candidate_key, load_candidates
from .guards import Defenses
from .literature import OfflineCacheMiss, PubMedClient, retrieve_for_pack
from .llm import client_from_env
from .pipeline import run_candidate
from .prompts import prompt_version

OUT_DIR = ROOT / "experiments/phase5"
SUCCESS_STATUSES = {"ok", "insufficient_evidence"}


def select(candidates: list[dict], args) -> list[dict]:
    chosen = candidates
    if args.disease:
        chosen = [c for c in chosen if c["disease_id"] == args.disease
                  or c["disease_name"].lower() == args.disease.lower()]
        if not chosen:
            sys.exit(f"No Phase 4 candidates for disease '{args.disease}'.")
        chosen = sorted(chosen, key=lambda c: c["prediction_rank"])[: args.limit]
    elif not args.all:
        sys.exit("Choose --disease <id or name> [--limit N] or --all.")
    return chosen


def _write_json_atomic(path: Path, payload) -> None:
    """Avoid corrupt or half-written JSON if the process is interrupted."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
    finally:
        if tmp.exists():
            tmp.unlink()


def _valid_completed_record(path: Path, key: str) -> bool:
    if not path.exists():
        return False
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        return record.get("candidate_id") == key and record.get("status") in SUCCESS_STATUSES
    except (OSError, ValueError, AttributeError):
        return False


def write_combined(out_dir: Path) -> list[dict]:
    records = []
    for path in sorted((out_dir / "candidates").glob("*.json")):
        item = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(item, dict):
            raise ValueError(f"Invalid Phase 5 record: {path}")
        records.append(item)
    _write_json_atomic(out_dir / "athar_phase5.json", records)
    return records


def _failure_record(key: str, step: str, error: Exception) -> dict:
    return {
        "candidate_id": key,
        "step": step,
        "error_type": type(error).__name__,
        "error": str(error)[:450],
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "traceback_tail": "".join(traceback.format_exception(type(error), error, error.__traceback__))[-3500:],
        "retryable": True,
    }


def _checkpoint(out_dir: Path, chosen: list[dict], llm, defenses: Defenses,
                input_path: Path, failures: Counter, skipped_cache: int,
                new_success: int) -> dict:
    records = write_combined(out_dir)
    keys = {r.get("candidate_id") for r in records if r.get("status") in SUCCESS_STATUSES}
    selected_keys = {candidate_key(c) for c in chosen}
    completed = len(selected_keys & keys)
    claims = [c for r in records for c in r.get("claims") or []]
    manifest = {
        "model": f"{llm.name}:{llm.model}",
        "prompt_version": prompt_version(),
        "defenses": defenses.as_dict(),
        "input": str(input_path.relative_to(ROOT)) if input_path.is_relative_to(ROOT) else str(input_path),
        "candidates": len(records),
        "selected_candidates": len(chosen),
        "selected_completed": completed,
        "selected_remaining": len(selected_keys) - completed,
        "selection_complete": completed == len(selected_keys),
        "new_completed_this_run": new_success,
        "failures_this_run": dict(failures),
        "offline_cache_misses_this_run": skipped_cache,
        "status": dict(Counter(r.get("status", "missing") for r in records)),
        "claims": dict(Counter(c.get("status", "missing") for c in claims)),
        "confidence": dict(Counter((r.get("confidence") or {}).get("level") for r in records if r.get("confidence"))),
        "literature_evidence": dict(Counter(r.get("literature_evidence", "none_found") for r in records)),
        "quarantined_papers": sum(len(r.get("quarantined_literature") or []) for r in records),
        "last_checkpoint_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    _write_json_atomic(out_dir / "run_manifest.json", manifest)
    return manifest


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="ATHAR Phase 5: resumable batch claim validation")
    ap.add_argument("--disease", help="EFO/MONDO id or exact disease name")
    ap.add_argument("--limit", type=int, default=10, help="top-N candidates for --disease")
    ap.add_argument("--all", action="store_true", help="run every Phase 4 candidate")
    ap.add_argument("--offline", action="store_true", help="use cached PubMed results only")
    ap.add_argument("--overwrite", action="store_true", help="redo successful candidates (keep old record if redo fails)")
    ap.add_argument("--no-defenses", action="store_true", help="disable prompt-injection defenses (experiments only)")
    ap.add_argument("--input", default=str(PHASE4_JSON))
    ap.add_argument("--out", default=str(OUT_DIR))
    ap.add_argument("--checkpoint-every", type=int, default=10, help="refresh combined JSON/manifest every N candidates")
    ap.add_argument("--max-new", type=int, default=0, help="stop after N newly completed candidates (0 = no limit)")
    ap.add_argument("--strict-completion", action="store_true", help="nonzero exit when any selected candidate remains incomplete")
    args = ap.parse_args(argv)
    if args.checkpoint_every < 1 or args.max_new < 0 or args.limit < 1:
        ap.error("--checkpoint-every and --limit must be positive; --max-new cannot be negative")

    out_dir = Path(args.out).resolve()
    (out_dir / "candidates").mkdir(parents=True, exist_ok=True)
    (out_dir / "failures").mkdir(parents=True, exist_ok=True)
    defenses = Defenses.all_off() if args.no_defenses else Defenses()
    llm = client_from_env()
    pubmed = PubMedClient(cache_dir=out_dir / "cache", offline=args.offline)
    input_path = Path(args.input).resolve()
    chosen = select(load_candidates(input_path), args)
    print(f"ATHAR Phase 5 | model {llm.name}:{llm.model} | prompts {prompt_version()} | {len(chosen)} candidates", flush=True)

    failures: Counter = Counter()
    cache_misses = 0
    success = 0
    processed = 0
    manifest = None
    try:
        for i, cand in enumerate(chosen, 1):
            key = candidate_key(cand)
            target = out_dir / "candidates" / f"{key}.json"
            failure_path = out_dir / "failures" / f"{key}.json"
            if not args.overwrite and _valid_completed_record(target, key):
                continue
            if args.max_new and success >= args.max_new:
                break
            processed += 1
            pack = build_evidence_pack(cand)
            step = "pubmed_retrieval"
            try:
                papers = retrieve_for_pack(pubmed, pack)
                step = "phase5_generation_validation"
                record = run_candidate(cand, llm, papers, defenses)
                if record.get("status") not in SUCCESS_STATUSES:
                    raise RuntimeError(f"Phase 5 did not complete: {record.get('status')}; {record.get('notes')}")
                if record.get("candidate_id") != key:
                    raise ValueError(f"Generated record candidate ID mismatch for {key}")
                _write_json_atomic(target, record)
                if failure_path.exists():
                    failure_path.unlink()
                success += 1
                counts = Counter(c["status"] for c in record.get("claims") or [])
                print(f"[{i}/{len(chosen)}] {key}: {record['status']}, "
                      f"{len(record.get('literature') or [])} papers, claims {dict(counts)}", flush=True)
            except OfflineCacheMiss as err:
                cache_misses += 1
                _write_json_atomic(failure_path, _failure_record(key, step, err))
                print(f"[{i}/{len(chosen)}] {key}: offline PubMed cache miss; will retry later", flush=True)
            except Exception as err:
                # Preserve previous successful output; don't create a 'completed'
                # generation_failed record that the next run would skip.
                failures[type(err).__name__] += 1
                _write_json_atomic(failure_path, _failure_record(key, step, err))
                print(f"[{i}/{len(chosen)}] {key}: {type(err).__name__}: {str(err)[:180]}; continuing", flush=True)
            if processed % args.checkpoint_every == 0:
                manifest = _checkpoint(out_dir, chosen, llm, defenses, input_path,
                                       failures, cache_misses, success)
                print(f"Checkpoint: {manifest['selected_completed']}/{len(chosen)} selected completed", flush=True)
    finally:
        # Also run on Ctrl+C, where the latest successful candidate JSON files
        # have already been written one-by-one.
        manifest = _checkpoint(out_dir, chosen, llm, defenses, input_path,
                               failures, cache_misses, success)
        print(json.dumps(manifest, indent=1), flush=True)

    if args.strict_completion and not manifest["selection_complete"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
