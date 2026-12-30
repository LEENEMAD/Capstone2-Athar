"""Read-only adapter over the team's Phase 3 + Phase 4 outputs.

Nothing here runs the model. By default it reads copies kept in backend/data/:
  athar_explanations.json   <- ATHAR repo: experiments/explanations/
  selected_diseases.csv     <- ATHAR repo: experiments/blends/rankings/
  athar_phase5.json         <- ATHAR repo: experiments/phase5/   (optional)

To read straight from the team repository instead, set ATHAR_ROOT to its path.
"""

from __future__ import annotations

import csv
import json
import os
import re
from functools import lru_cache
from pathlib import Path

RANKINGS_DIR = "experiments/blends/rankings"
MODEL_VERSION = "Final blend · R-GCN + DistMult + similar-diseases rule · score_005 graph (locked)"

RESEARCH_WARNING = (
    "ATHAR results are research hypotheses only. They do not establish clinical "
    "safety or effectiveness and are not medical recommendations."
)

TIER_MEANING = {
    "A": "Strong validation record for this disease: the typical hidden drug ranked in the top 20.",
    "B": "Good validation record: the typical hidden drug ranked in the top 60.",
    "C": "Weak validation record: passes on one or two strong hits only. Use with caution.",
}

DISEASE_ID_RE = re.compile(r"^(EFO|MONDO)_\d{7}$")
DRUG_ID_RE = re.compile(r"^CHEMBL\d{1,10}$")
CANDIDATE_SEP = "__"


DATA_DIR = Path(__file__).resolve().parents[1] / "data"


def data_paths() -> tuple[Path, Path, Path]:
    env = os.environ.get("ATHAR_ROOT")
    if env:
        root = Path(env).resolve()
        return (
            root / "experiments/explanations/athar_explanations.json",
            root / RANKINGS_DIR / "selected_diseases.csv",
            root / "experiments/phase5/athar_phase5.json",
        )
    return (DATA_DIR / "athar_explanations.json", DATA_DIR / "selected_diseases.csv",
            DATA_DIR / "athar_phase5.json")


def _phase5_view(rec: dict) -> dict:
    """Shape one Phase 5 record for the API."""
    claims = []
    for c in rec.get("claims") or []:
        lit = c.get("literature_check") or {}
        claims.append({
            "id": c["id"], "text": c["text"], "type": c.get("type", ""),
            "status": c["status"], "evidence_ids": c.get("evidence") or [],
            "reason": c.get("reason", ""),
            "quote": lit.get("quote") or None, "quote_pmid": lit.get("pmid") or None,
        })
    literature = [{
        "id": p["id"], "pmid": p["pmid"], "title": p.get("title") or "",
        "source": p.get("journal") or "PubMed", "year": p.get("year"), "url": p.get("url") or "",
    } for p in rec.get("literature") or []]
    meta = rec.get("meta") or {}
    return {
        "explanation": rec.get("explanation"),
        "claims": claims,
        "literature": literature,
        "confidence": rec.get("confidence"),
        "literature_evidence": rec.get("literature_evidence"),
        "phase5_status": rec.get("status"),
        "phase5_notes": rec.get("notes") or [],
        "generated_by": f"{meta.get('provider')}:{meta.get('model')}" if meta.get("model") else None,
    }


def _parse_series_text(value):
    """Phase 4 stored some list columns as the printed repr of a Polars Series,
    e.g. "shape: (1,)\\nSeries: '' [str]\\n[\\n\\t\\"OPEN_TARGETS\\"\\n]".
    Recover the items and report whether any were cut off ("…")."""
    if value is None:
        return [], False
    if isinstance(value, list):
        return [str(v) for v in value], False
    text = str(value)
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


def _relation_label(value: str | None) -> str:
    if not value:
        return "Unknown"
    return value.split("::")[-1].replace("_", " ").capitalize()


class AtharRepository:
    def __init__(self, phase5_path: Path | None = None):
        explanations_path, diseases_path, default_phase5 = data_paths()
        phase5_path = phase5_path or default_phase5
        self._phase5 = {}
        if phase5_path.exists():
            with phase5_path.open(encoding="utf-8") as f:
                self._phase5 = {r["candidate_id"]: r for r in json.load(f)}
        with explanations_path.open(encoding="utf-8") as f:
            records = json.load(f)
        with diseases_path.open(encoding="utf-8", newline="") as f:
            disease_rows = list(csv.DictReader(f))

        self._by_key = {(r["disease_id"], r["drug_id"]): r for r in records}
        self._by_disease: dict[str, list[dict]] = {}
        for r in records:
            self._by_disease.setdefault(r["disease_id"], []).append(r)
        for items in self._by_disease.values():
            items.sort(key=lambda r: r["prediction_rank"])

        self._diseases = {}
        for row in disease_rows:
            did = row["disease_id"]
            if did not in self._by_disease:
                continue
            self._diseases[did] = {
                "id": did,
                "name": row["disease_name"],
                "confidence_tier": row["confidence_tier"],
                "tier_meaning": TIER_MEANING.get(row["confidence_tier"], ""),
                "validation_mrr": float(row["validation_MRR"]),
                "validation_queries": int(row["validation_queries"]),
                "median_rank": float(row["median_rank"]),
                "disease_genes": int(row["disease_genes"]),
                "candidate_count": len(self._served(did)),
            }

    # ---- diseases -------------------------------------------------------
    def list_diseases(self, search: str = "") -> list[dict]:
        text = search.strip().lower()
        items = [
            d for d in self._diseases.values()
            if not text or text in d["name"].lower() or text in d["id"].lower()
        ]
        return sorted(items, key=lambda d: (d["confidence_tier"], d["name"].lower()))

    def get_disease(self, disease_id: str) -> dict | None:
        return self._diseases.get(disease_id)

    # ---- candidates -----------------------------------------------------
    @staticmethod
    def candidate_id(disease_id: str, drug_id: str) -> str:
        return f"{disease_id}{CANDIDATE_SEP}{drug_id}"

    @staticmethod
    def split_candidate_id(candidate_id: str) -> tuple[str, str] | None:
        parts = candidate_id.split(CANDIDATE_SEP)
        if len(parts) != 2:
            return None
        disease_id, drug_id = parts
        if not DISEASE_ID_RE.match(disease_id) or not DRUG_ID_RE.match(drug_id):
            return None
        return disease_id, drug_id

    def _warnings(self, r: dict) -> list[dict]:
        out = []
        if r.get("indication_history_warning"):
            out.append({"code": "few_known_uses", "message": r["indication_history_warning"]})
        if r.get("possible_duplicate_form"):
            out.append({
                "code": "possible_duplicate_form",
                "message": r.get("duplicate_review_warning")
                or "This candidate may be another form of a drug in the same list.",
            })
        if r.get("shared_gene_paths", 0) == 0:
            out.append({
                "code": "no_shared_genes",
                "message": "No shared gene was found between this drug and the disease in the "
                           "model graph. This does not mean no biological link exists.",
            })
        return out

    def _summary(self, r: dict, low: float, high: float) -> dict:
        span = high - low
        relative = 1.0 if span == 0 else (r["model_score"] - low) / span
        return {
            "id": self.candidate_id(r["disease_id"], r["drug_id"]),
            "drug_id": r["drug_id"],
            "drug_name": r["drug_name"].title(),
            "rank": r["prediction_rank"],
            "rank_all": r["rank_all"],
            "model_score": r["model_score"],
            "relative_score": round(max(0.0, min(1.0, relative)), 4),
            "confidence_tier": r["confidence_tier"],
            "training_indications": r["training_indications"],
            "shared_gene_paths": r["shared_gene_paths"],
            "warnings": self._warnings(r),
            "confidence_level": ((self._phase5.get(self.candidate_id(r["disease_id"], r["drug_id"])) or {})
                                 .get("confidence") or {}).get("level"),
            "literature_evidence": (self._phase5.get(self.candidate_id(r["disease_id"], r["drug_id"])) or {})
                                   .get("literature_evidence"),
        }

    def _score_range(self, disease_id: str) -> tuple[float, float]:
        scores = [r["model_score"] for r in self._by_disease.get(disease_id, [])]
        return (min(scores), max(scores)) if scores else (0.0, 0.0)

    def _served(self, disease_id: str) -> list[dict]:
        """Candidates served for a disease: only those with a validated Phase 5 explanation.

        When no Phase 5 output is loaded at all, the full ranking is served, so a
        checkout that has not run Phase 5 still works.
        """
        rows = self._by_disease.get(disease_id, [])
        if not self._phase5:
            return rows
        return [r for r in rows
                if self.candidate_id(r["disease_id"], r["drug_id"]) in self._phase5]

    def ranked_candidates(self, disease_id: str, limit: int) -> list[dict]:
        low, high = self._score_range(disease_id)
        return [self._summary(r, low, high) for r in self._served(disease_id)[:limit]]

    def candidate_detail(self, candidate_id: str) -> dict | None:
        key = self.split_candidate_id(candidate_id)
        if not key or key not in self._by_key:
            return None
        r = self._by_key[key]
        # A candidate without a validated Phase 5 explanation is not served at all.
        if self._phase5 and self.candidate_id(r["disease_id"], r["drug_id"]) not in self._phase5:
            return None
        low, high = self._score_range(r["disease_id"])
        detail = self._summary(r, low, high)

        evidence = []
        for e in sorted(r.get("evidence") or [],
                        key=lambda e: e.get("disease_gene_evidence_score") or 0, reverse=True):
            moa, moa_cut = _parse_series_text(e.get("mechanisms_of_action"))
            drug_src, _ = _parse_series_text(e.get("drug_direct_sources"))
            dis_src, _ = _parse_series_text(e.get("disease_direct_sources"))
            evidence.append({
                "gene_id": e["gene_id"],
                "gene_symbol": e["gene_symbol"],
                "gene_name": e.get("gene_name") or "",
                "drug_gene_relation": _relation_label(e.get("drug_gene_relation")),
                "disease_gene_relation": _relation_label(e.get("disease_gene_relation")),
                "disease_gene_evidence_score": e.get("disease_gene_evidence_score"),
                "disease_gene_evidence_count": e.get("disease_gene_evidence_count"),
                "mechanisms_of_action": moa,
                "mechanism_truncated": moa_cut,
                "drug_sources": drug_src,
                "disease_sources": dis_src,
                "relation_conflict": bool(e.get("relation_conflict")),
            })

        detail.update({
            "disease": self._diseases[r["disease_id"]],
            "evidence": evidence,
            "limitation": r.get("limitation", ""),
            "research_warning": RESEARCH_WARNING,
            # Phase 5 (written explanation, claim validation, literature), when available.
            "explanation": None, "claims": [], "literature": [], "confidence": None,
            "literature_evidence": None,
            "phase5_status": None, "phase5_notes": [], "generated_by": None,
        })
        phase5 = self._phase5.get(detail["id"])
        if phase5:
            detail.update(_phase5_view(phase5))
        return detail


@lru_cache(maxsize=1)
def get_repository() -> AtharRepository:
    return AtharRepository()
