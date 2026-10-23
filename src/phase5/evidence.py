"""
Phase 5 - evidence packs.

Turns one Phase 4 candidate (from experiments/explanations/athar_explanations.json)
into a clean, bounded "evidence pack": the only facts the language model is
allowed to talk about. Every item gets a short id (G1, G2, ...) that claims must
cite, which is what makes claims checkable later.

Also repairs the Phase 4 export bug where list columns were saved as the printed
repr of a Polars Series ("shape: (1,)\\nSeries: ..."). Text that was cut off with
"..." in that repr cannot be recovered here; it is flagged as truncated so the
verifier never treats it as complete.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PHASE4_JSON = ROOT / "experiments/explanations/athar_explanations.json"

MAX_GENES = 8

# Salt and form suffixes removed when matching or searching for a drug name.
DRUG_FORM_WORDS = {
    "hydrochloride", "dihydrochloride", "hydrobromide", "hcl", "sodium", "disodium",
    "potassium", "calcium", "magnesium", "mesylate", "dimesylate", "mesilate",
    "maleate", "malate", "s-malate", "citrate", "sulfate", "sulphate", "phosphate",
    "acetate", "tartrate", "bitartrate", "fumarate", "succinate", "besylate",
    "tosylate", "anhydrous", "monohydrate", "dihydrate", "trihydrate", "hydrate",
    "bromide", "chloride", "nitrate", "lactate", "gluconate", "trifluoroacetate",
}


def parse_list_field(value) -> tuple[list[str], bool]:
    """Return (items, truncated) for a Phase 4 list field in either format."""
    if value is None:
        return [], False
    if isinstance(value, list):
        return [str(v) for v in value if v is not None], False
    text = str(value)
    if text.startswith("["):
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                return [str(v) for v in parsed if v is not None], False
        except json.JSONDecodeError:
            pass
    if not text.startswith("shape:"):
        return [text], False
    items, truncated = [], False
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith('"'):
            continue
        item = line.strip('"')
        if item.endswith("…"):
            truncated = True
            item = item.rstrip("…").rstrip()
        items.append(item)
    return items, truncated


def relation_name(raw: str | None) -> str:
    """'DRUG_GENE::POSITIVE_ALLOSTERIC_MODULATOR' -> 'POSITIVE_ALLOSTERIC_MODULATOR'."""
    return (raw or "UNKNOWN").split("::")[-1].upper()


def readable(name: str) -> str:
    return name.replace("_", " ").lower()


def drug_base_name(name: str) -> str:
    """'MITOXANTRONE HYDROCHLORIDE' -> 'mitoxantrone'. Keeps multi-word names
    such as 'mycophenolate mofetil' or 'inotuzumab ozogamicin'."""
    words = [w for w in re.split(r"\s+", name.strip().lower()) if w]
    kept = [w for w in words if w not in DRUG_FORM_WORDS]
    return " ".join(kept or words)


def load_candidates(path: Path = PHASE4_JSON) -> list[dict]:
    with Path(path).open(encoding="utf-8") as f:
        return json.load(f)


def candidate_key(candidate: dict) -> str:
    return f"{candidate['disease_id']}__{candidate['drug_id']}"


def build_evidence_pack(candidate: dict, max_genes: int = MAX_GENES) -> dict:
    """The bounded set of graph facts for one drug-disease pair."""
    genes = []
    ordered = sorted(
        candidate.get("evidence") or [],
        key=lambda e: (e.get("disease_gene_evidence_score") or 0),
        reverse=True,
    )
    seen = set()
    for e in ordered:
        if e["gene_id"] in seen:
            continue
        seen.add(e["gene_id"])
        mechanisms, truncated = parse_list_field(e.get("mechanisms_of_action"))
        drug_src, _ = parse_list_field(e.get("drug_direct_sources"))
        dis_src, _ = parse_list_field(e.get("disease_direct_sources"))
        genes.append({
            "id": f"G{len(genes) + 1}",
            "gene_id": e["gene_id"],
            "symbol": e["gene_symbol"],
            "name": e.get("gene_name") or "",
            "drug_relation": relation_name(e.get("drug_gene_relation")),
            "disease_relation": relation_name(e.get("disease_gene_relation")),
            "disease_evidence_score": e.get("disease_gene_evidence_score"),
            "disease_evidence_count": e.get("disease_gene_evidence_count"),
            "mechanisms": mechanisms,
            "mechanism_truncated": truncated,
            "sources": sorted(set(drug_src + dis_src)),
        })
        if len(genes) >= max_genes:
            break

    return {
        "candidate_id": candidate_key(candidate),
        "drug": {
            "id": candidate["drug_id"],
            "name": candidate["drug_name"].lower(),
            "base_name": drug_base_name(candidate["drug_name"]),
            "known_uses": candidate.get("training_indications"),
        },
        "disease": {"id": candidate["disease_id"], "name": candidate["disease_name"]},
        "rank": candidate.get("prediction_rank"),
        "confidence_tier": candidate.get("confidence_tier"),
        "genes": genes,
        "total_shared_genes": candidate.get("shared_gene_paths", len(genes)),
        "warnings": [
            w for w in (
                candidate.get("indication_history_warning"),
                candidate.get("duplicate_review_warning") if candidate.get("possible_duplicate_form") else None,
            ) if w
        ],
    }


def allowed_terms(pack: dict) -> set[str]:
    """Lower-case names the explanation may mention (drug, disease, genes)."""
    terms = {pack["drug"]["name"], pack["drug"]["base_name"], pack["disease"]["name"].lower()}
    for g in pack["genes"]:
        terms.add(g["symbol"].lower())
        if g["name"]:
            terms.add(g["name"].lower())
    return {t for t in terms if t}


def pack_as_prompt_text(pack: dict) -> str:
    """Compact, model-readable view of the graph facts."""
    lines = [
        f"DRUG: {pack['drug']['base_name']} ({pack['drug']['id']}); "
        f"already linked to {pack['drug']['known_uses']} other diseases in the graph",
        f"DISEASE: {pack['disease']['name']} ({pack['disease']['id']})",
        f"MODEL RANK FOR THIS DISEASE: {pack['rank']}",
        "",
        "GRAPH FACTS (drug -> gene <- disease):",
    ]
    if not pack["genes"]:
        lines.append("(none: no shared gene was found in the graph)")
    for g in pack["genes"]:
        mech = "; ".join(g["mechanisms"]) or "not recorded"
        if g["mechanism_truncated"]:
            mech += " [text incomplete in source]"
        score = g["disease_evidence_score"]
        lines.append(
            f"[{g['id']}] {pack['drug']['base_name']} --{readable(g['drug_relation'])}--> "
            f"{g['symbol']} ({g['name']}); {g['symbol']} --associated with--> "
            f"{pack['disease']['name']} (evidence score "
            f"{'n/a' if score is None else f'{score:.2f}'}, "
            f"{g['disease_evidence_count'] or 0} records); mechanism: {mech}"
        )
    return "\n".join(lines)
