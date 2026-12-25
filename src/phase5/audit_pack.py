"""
Phase 5 - build the reviewer's pack for an audit sample.

The first audit was labelled by a clinician reading a per-row dossier rather
than the bare CSV. This rebuilds that pack for the current audit_sample.csv:

  audit_sample.csv    the sample, with the reviewer's columns added
                      (human_label, notes, ai_suggested_label, ai_reason)
  audit_evidence.txt  one block per row: the claim, what it cited, the cited
                      paper with its quotation and full abstract, the judge's
                      stated reason, and every graph fact behind the candidate

Abstracts come from the PubMed cache (experiments/phase5/cache/, kept out of
git). Where a paper is not cached the block says so instead of leaving the
reviewer to guess; re-run this where the cache exists to fill those in.

    python -m src.phase5.audit_pack
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from .audit import AUDIT_DIR, SAMPLE
from .evidence import PHASE4_JSON, build_evidence_pack, candidate_key, pack_as_prompt_text
from .literature import CACHE_DIR
from .run import OUT_DIR

EVIDENCE = AUDIT_DIR / "audit_evidence.txt"
REVIEWER_FIELDS = ["human_label", "notes", "ai_suggested_label", "ai_reason"]


def cached_paper(pmid: str, cache_dir: Path) -> dict | None:
    path = cache_dir / "papers" / f"{pmid}.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return None


def graph_lines(pack: dict) -> list[str]:
    """The [G1].. lines exactly as the model was shown them."""
    text = pack_as_prompt_text(pack)
    return [f"  {line.strip()}" for line in text.splitlines() if line.strip().startswith("[G")]


def block(n: int, row: dict, record: dict, pack: dict, cache_dir: Path) -> str:
    claim = next((c for c in record.get("claims") or [] if c["id"] == row["claim_id"]), {})
    check = claim.get("literature_check") or {}
    out = [f"########## ROW {n}  {row['candidate_id']} {row['claim_id']}  type={row['type']}",
           f"DRUG={record.get('drug_name')}  DISEASE={record.get('disease_name')}",
           f"CLAIM: {row['claim']}",
           f"CITED: {claim.get('evidence')}  REASON: {row['reason']}"]
    pmid = str(row.get("pmid") or "")
    if pmid:
        paper = next((p for p in record.get("literature") or [] if str(p.get("pmid")) == pmid), {})
        out.append(f"PMID {pmid}: {paper.get('title', '')}")
        out.append(f"QUOTE: {row.get('quote', '')}")
        if check.get("detail"):
            out.append(f"JUDGE: {check['detail']}")
        full = cached_paper(pmid, cache_dir)
        if full and full.get("abstract"):
            out.append(f"ABSTRACT: {full['abstract']}")
        else:
            out.append(f"ABSTRACT: [not in the local PubMed cache; read it at "
                       f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/]")
    out.extend(graph_lines(pack))
    return "\n".join(out)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dir", type=Path, default=OUT_DIR, help="Phase 5 output directory")
    ap.add_argument("--cache", type=Path, default=CACHE_DIR, help="PubMed cache directory")
    args = ap.parse_args(argv)

    if not SAMPLE.exists():
        raise SystemExit(f"No sample at {SAMPLE}. Run: python -m src.phase5.audit export --n 60")
    rows = list(csv.DictReader(SAMPLE.open(encoding="utf-8")))
    packs = {candidate_key(c): build_evidence_pack(c)
             for c in json.loads(PHASE4_JSON.read_text(encoding="utf-8"))}

    blocks, missing = [], 0
    for n, row in enumerate(rows, 1):
        path = args.dir / "candidates" / f"{row['candidate_id']}.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        text = block(n, row, record, packs[row["candidate_id"]], args.cache)
        if "[not in the local PubMed cache" in text:
            missing += 1
        blocks.append(text)
    EVIDENCE.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")

    fields = list(rows[0]) + [f for f in REVIEWER_FIELDS if f not in rows[0]]
    with SAMPLE.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({**{k: "" for k in REVIEWER_FIELDS}, **row})

    print(json.dumps({"rows": len(rows), "evidence_file": str(EVIDENCE),
                      "sample_file": str(SAMPLE), "columns": fields,
                      "rows_without_a_cached_abstract": missing}, indent=1))


if __name__ == "__main__":
    main()
