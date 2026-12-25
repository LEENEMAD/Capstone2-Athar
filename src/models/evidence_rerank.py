"""ATHAR experimental evidence-aware research prioritization (Phase 3+4).

This DOES NOT retrain or replace the locked Phase 3 ensemble. It reorders the
already-ranked Phase 4 TOP-10 candidates within each disease. It is a research
triage heuristic, not a clinical efficacy score or a validated accuracy gain.

Runs offline with Python standard library (no Ollama, network, GPU or heavy ML).
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

VERSION = "evidence_priority_v1"
DEFAULT_INPUT = Path("ATHAR-web/backend/data/athar_explanations.json")
DEFAULT_OUTPUT = Path("experiments/prioritization/evidence_priority_v1")

# These weights indicate interpretability of a graph relationship for research
# triage, NOT established therapeutic efficacy or certainty.
ACTION_RELATIONS = {
    "INHIBITOR", "BLOCKER", "ANTAGONIST", "INVERSE_AGONIST", "AGONIST",
    "PARTIAL_AGONIST", "ACTIVATOR", "POSITIVE_ALLOSTERIC_MODULATOR",
    "NEGATIVE_ALLOSTERIC_MODULATOR", "POSITIVE_MODULATOR", "OPENER",
}
OTHER_PHARMACODYNAMIC = {"MODULATOR", "CROSS_LINKING_AGENT", "BINDING_AGENT"}
GENERIC_TARGET = {"TARGET"}
PHARMACOKINETIC = {"ENZYME", "TRANSPORTER", "CARRIER"}

FIELDS = [
    "disease_id", "disease_name", "drug_id", "drug_name", "original_rank",
    "priority_rank", "rank_change", "model_score", "model_normalized",
    "graph_signal", "priority_score", "shared_gene_paths", "actionable_paths",
    "generic_target_paths", "pk_paths", "other_paths", "best_gene",
    "best_relation", "best_gene_disease_score", "possible_duplicate_form",
    "evidence_note", "version",
]


def _number(value, default=0.0):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if math.isfinite(out) else default


def _clamp(value):
    return max(0.0, min(1.0, value))


def _relation_kind(relation):
    rel = str(relation or "").split("::")[-1].upper()
    if rel in ACTION_RELATIONS:
        return "action", 1.0
    if rel in OTHER_PHARMACODYNAMIC:
        return "other_pharmacodynamic", 0.75
    if rel in GENERIC_TARGET:
        return "generic", 0.45
    if rel in PHARMACOKINETIC:
        return "pk", 0.10
    return "other", 0.15


def graph_features(record):
    """Bounded graph triage signal; de-duplicates genes to prevent path inflation.

    Disease-gene association scores are not proof of treatment effectiveness.
    Low importance for enzymes/transporters/carriers intentionally avoids
    mistaking pharmacokinetics for therapeutic action.
    """
    per_gene = {}
    counts = Counter()
    for edge in record.get("evidence") or []:
        symbol = str(edge.get("gene_symbol") or edge.get("gene_id") or "").strip()
        if not symbol:
            continue
        kind, relation_weight = _relation_kind(edge.get("drug_gene_relation"))
        counts[kind] += 1
        assoc = _clamp(_number(edge.get("disease_gene_evidence_score")))
        n = max(0, _number(edge.get("disease_gene_evidence_count")))
        # Saturation: 100+ records do not outweigh individual study relevance.
        record_factor = 0.75 + 0.25 * min(1.0, math.log1p(n) / math.log1p(100))
        conflict_factor = 0.5 if edge.get("relation_conflict") else 1.0
        score = relation_weight * assoc * record_factor * conflict_factor
        feature = (score, symbol, str(edge.get("drug_gene_relation") or "").split("::")[-1], assoc)
        if symbol not in per_gene or feature[0] > per_gene[symbol][0]:
            per_gene[symbol] = feature
    sorted_edges = sorted(per_gene.values(), key=lambda e: (-e[0], e[1]))
    first = sorted_edges[0] if sorted_edges else (0, "", "", 0)
    second_score = sorted_edges[1][0] if len(sorted_edges) > 1 else 0.0
    # Only the best two distinct genes contribute; prevents degree-based rewards.
    signal = _clamp(0.85 * first[0] + 0.15 * second_score)
    return {
        "graph_signal": signal,
        "actionable_paths": counts["action"] + counts["other_pharmacodynamic"],
        "generic_target_paths": counts["generic"],
        "pk_paths": counts["pk"],
        "other_paths": counts["other"],
        "best_gene": first[1],
        "best_relation": first[2],
        "best_gene_disease_score": first[3],
    }


def _note(features, record):
    if not record.get("evidence"):
        return "No shared-gene path in this graph; absence is not evidence of ineffectiveness."
    if not features["actionable_paths"] and not features["generic_target_paths"]:
        return "Only pharmacokinetic/other graph links; not a demonstrated therapeutic mechanism."
    if record.get("possible_duplicate_form"):
        return "Possible duplicate formulation; requires chemical identity review."
    if features["best_relation"] == "TARGET":
        return "Generic target relationship; molecular action and clinical effect not established."
    return "Graph relationship supports biological follow-up, not treatment efficacy."


def rerank(records, evidence_weight=0.30):
    """Per-disease comparison of locked model rank and experimental priority.

    Input may contain multiple diseases, at most top-10 or more per disease.
    Original rank is preserved; there is no global disease score calibration.
    """
    if not 0 <= evidence_weight <= 1:
        raise ValueError("evidence_weight must be between 0 and 1")
    if not records:
        raise ValueError("No candidate records provided")
    groups = defaultdict(list)
    keys = set()
    for record in records:
        did, drug = str(record["disease_id"]), str(record["drug_id"])
        if (did, drug) in keys:
            raise ValueError(f"Duplicate candidate {did}__{drug}")
        keys.add((did, drug))
        groups[did].append(record)

    result = []
    for did in sorted(groups):
        group = sorted(groups[did], key=lambda r: (int(r["prediction_rank"]), r["drug_id"]))
        vals = [_number(r.get("model_score")) for r in group]
        low, high = min(vals), max(vals)
        rows = []
        for r in group:
            features = graph_features(r)
            # If every score is equal, respect original rank as tie breaker.
            model_normalized = (float(r["model_score"]) - low) / (high-low) if high > low else 0.5
            duplicate_penalty = 0.05 if r.get("possible_duplicate_form") else 0.0
            priority = ((1-evidence_weight)*model_normalized
                        + evidence_weight*features["graph_signal"] - duplicate_penalty)
            rows.append({
                "disease_id": did, "disease_name": r.get("disease_name", ""),
                "drug_id": r["drug_id"], "drug_name": r.get("drug_name", ""),
                "original_rank": int(r["prediction_rank"]),
                "model_score": float(r["model_score"]),
                "model_normalized": round(model_normalized, 6),
                "graph_signal": round(features["graph_signal"], 6),
                "priority_score": round(priority, 6),
                "shared_gene_paths": int(r.get("shared_gene_paths") or 0),
                **{k: features[k] for k in ("actionable_paths", "generic_target_paths",
                                                 "pk_paths", "other_paths", "best_gene", "best_relation")},
                "best_gene_disease_score": round(features["best_gene_disease_score"], 6),
                "possible_duplicate_form": bool(r.get("possible_duplicate_form")),
                "evidence_note": _note(features, r), "version": VERSION,
            })
        rows.sort(key=lambda r: (-r["priority_score"], r["original_rank"], r["drug_id"]))
        for i, row in enumerate(rows, start=1):
            row["priority_rank"] = i
            row["rank_change"] = row["original_rank"] - i
            result.append(row)
    return result


def summarize(rows, weight):
    groups = defaultdict(list)
    for row in rows:
        groups[row["disease_id"]].append(row)
    num = len(groups)
    moves = sum(r["rank_change"] != 0 for r in rows)
    changed_top = 0
    promoted_path = 0
    for group in groups.values():
        old = min(group, key=lambda r: r["original_rank"])
        new = min(group, key=lambda r: r["priority_rank"])
        if old["drug_id"] != new["drug_id"]:
            changed_top += 1
        if (not old["actionable_paths"] and new["actionable_paths"]):
            promoted_path += 1
    return {
        "version": VERSION, "diseases": num, "candidates": len(rows),
        "evidence_weight": weight, "model_weight": round(1-weight, 6),
        "candidates_reordered": moves, "diseases_new_top_candidate": changed_top,
        "new_top_candidate_has_action_path_when_old_did_not": promoted_path,
        "limits": [
            "Heuristic research-priority reranking of available top candidates, not retraining.",
            "No held-out indications or independent clinical labels evaluated.",
            "Graph association scores and action types do not establish drug efficacy.",
            "May not find promising drugs outside the original top-k set.",
            "Possible duplicate drug forms require expert chemical review.",
        ],
    }


def write_outputs(rows, out_dir, evidence_weight):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_csv = out_dir / "candidate_priority.csv"
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    summary = summarize(rows, evidence_weight)
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2)+"\n", encoding="utf-8")
    out_md = out_dir / "REPORT.md"
    out_md.write_text(
        "# ATHAR experimental candidate prioritization\n\n"
        f"Input: {summary['candidates']} candidates from {summary['diseases']} diseases.\n\n"
        f"Evidence weight: {evidence_weight:.2f}; original model weight: {1-evidence_weight:.2f}.\n\n"
        f"Candidates that moved: {summary['candidates_reordered']}. "
        f"Diseases with a changed #1 candidate: {summary['diseases_new_top_candidate']}.\n\n"
        "## What this is\nAn explainable, **experimental research-triage ranking** of already-ranked candidates. "
        "The original prediction rank and score are preserved in the CSV.\n\n"
        "## What this is not\nIt is **not** an improvement in predictive MRR, drug discovery accuracy, "
        "safety, novelty, or demonstrated clinical effectiveness. There is no independent ground-truth "
        "evaluation in these precomputed top-k results.\n\n"
        "## Heuristic\nFor each disease, normalize original scores among the available "
        "candidates; compute a bounded graph signal from the two best **distinct** disease-linked genes, "
        "with stronger weight for recorded drug actions and minimal weight for metabolism/transport "
        "edges. Apply a small penalty to flagged possible duplicate forms; combine signals.\n\n"
        "## Next real AI validation\nGenerate validation-split rankings for **all candidate drugs**, "
        "compute equivalent graph features strictly from training-only edges, "
        "and use disease-grouped cross-validation. Compare MRR, Hits@10 and candidate relevance "
        "against the unchanged locked baseline. Avoid using previously held-out indications to "
        "derive graph features or filters. The locked test set should remain sealed.\n",
        encoding="utf-8",
    )
    return out_csv, out_md, summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT,
                        help="Phase 4 athar_explanations.json (precomputed top-k)")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT,
                        help="New output directory; does not overwrite Phase 3/4 exports")
    parser.add_argument("--evidence-weight", type=float, default=0.30)
    args = parser.parse_args(argv)
    records = json.loads(args.input.read_text(encoding="utf-8"))
    rows = rerank(records, evidence_weight=args.evidence_weight)
    csv_path, report_path, summary = write_outputs(rows, args.output, args.evidence_weight)
    print("ATHAR evidence-aware research prioritization (experimental)")
    for k in ("diseases", "candidates", "evidence_weight", "candidates_reordered", "diseases_new_top_candidate"):
        print(f"{k}: {summary[k]}")
    print(f"CSV: {csv_path}\nReport: {report_path}")
    print("No model retrained. No accuracy improvement claimed. Existing exports unchanged.")


if __name__ == "__main__":
    main()
