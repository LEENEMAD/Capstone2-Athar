"""Conservative ATHAR Phase 5 literature tagging improvement.

Run from ATHAR root:
  python improve_athar_literature_selection.py          # preview only
  python improve_athar_literature_selection.py --apply  # backup and apply

Does not fetch PubMed data, rerun LLMs, or overwrite generated results.
"""
from __future__ import annotations

import argparse
import ast
from datetime import datetime, timezone
from pathlib import Path
import shutil

TARGET = Path("src/phase5/literature.py")
OLD_DIRECT = '''    direct = ("drug_disease" in query_kinds
              and _direct_candidate(paper, drug, disease))'''
NEW_DIRECT = '''    # Identify direct candidates by the paper content, not only by which
    # PubMed query discovered the paper. A gene-path search may find a relevant
    # drug-disease experiment. This remains a heuristic pre-screen, not proof.
    direct = _direct_candidate(paper, drug, disease)'''
OLD_GRAPH = '''    graph_kinds = {k for k in query_kinds
                   if k in ("drug_gene", "gene_disease")}'''
NEW_GRAPH = '''    # Search provenance alone is not enough to label a paper as evidence.
    # Keep a gene-disease tag only if the disease is actually mentioned, and
    # a drug-gene tag only if the candidate drug is actually mentioned.
    # The original query kinds remain available as retrieval_matches.
    graph_kinds = set()
    if "gene_disease" in query_kinds and has_disease:
        graph_kinds.add("gene_disease")
    if "drug_gene" in query_kinds and has_drug:
        graph_kinds.add("drug_gene")'''


def transform(code: str) -> str:
    if NEW_DIRECT in code and NEW_GRAPH in code:
        return code
    if code.count(OLD_DIRECT) != 1 or code.count(OLD_GRAPH) != 1:
        raise ValueError("Source differs from the reviewed ATHAR literature.py; not applying a blind edit.")
    updated = code.replace(OLD_DIRECT, NEW_DIRECT).replace(OLD_GRAPH, NEW_GRAPH)
    ast.parse(updated, filename=str(TARGET))
    return updated


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if not TARGET.is_file():
        raise SystemExit(f"Missing {TARGET}: run this from your ATHAR project root.")
    old = TARGET.read_text(encoding="utf-8")
    try:
        new = transform(old)
    except ValueError as exc:
        raise SystemExit(f"STOP: {exc}")
    if old == new:
        print("Already applied; no changes needed.")
        return
    print("Ready: modify 2 internal literature classification rules in", TARGET)
    print(" - Promote genuinely direct drug-disease studies found through gene searches.")
    print(" - Require a matching drug/disease mention for gene-search evidence tags.")
    print(" - Keep original retrieval_matches and all PubMed caches unchanged.")
    if not args.apply:
        print("PREVIEW ONLY; run with --apply to make a backed-up change.")
        return
    backup_dir = Path("experiments/phase5/backups")
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = backup_dir / f"literature_before_selection_fix_{stamp}.py"
    if backup.exists():
        raise SystemExit("Backup already exists; no changes made.")
    shutil.copy2(TARGET, backup)
    TARGET.write_text(new, encoding="utf-8")
    print("BACKUP:", backup)
    print("UPDATED:", TARGET)
    print("Next: run existing Phase 5 tests. Existing results will not change until regeneration.")

if __name__ == "__main__":
    main()
