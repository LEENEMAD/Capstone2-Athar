"""
Phase 5 - one candidate, end to end:

  evidence pack -> literature (retrieve, sanitize, quarantine) -> claims from the
  language model -> validate every claim -> put only supported claims in
  the explanation; retain partial/unsupported claims for review -> confidence
"""

from __future__ import annotations

from datetime import datetime, timezone

from .confidence import confidence
from .evidence import allowed_terms, build_evidence_pack, pack_as_prompt_text
from .guards import Defenses, injection_signals, new_boundary, sanitize_text, spotlight_rule, wrap_documents
from .llm import LLMClient, LLMError, LLMTimeoutError
from .prompts import CLAIM_TYPES, GENERATION_SYSTEM, GENERATION_USER, prompt_version
from .verify import PARTIAL, SUPPORTED, validate_claims

MAX_CLAIMS = 7


def explanation_from_claims(claims: list[dict]) -> str | None:
    """Return only claims that received full automated support.

    PARTIAL and UNSUPPORTED claims stay in the detailed claim record.
    'supported' remains an automated judgement, not clinical validation.
    """
    return " ".join(c["text"] for c in claims if c.get("status") == SUPPORTED) or None


def prepare_literature(papers: list[dict], defenses: Defenses) -> tuple[list[dict], list[dict]]:
    """Returns (kept papers with ids P1.., quarantined papers with reasons)."""
    kept, quarantined = [], []
    for p in papers:
        title, abstract = p.get("title", ""), p.get("abstract", "")
        signals = injection_signals(f"{title}\n{abstract}")
        if defenses.sanitize:
            title, abstract = sanitize_text(title, 400), sanitize_text(abstract)
        if signals and defenses.quarantine:
            quarantined.append({"pmid": p["pmid"], "signals": signals})
            continue
        kept.append({**p, "title": title, "abstract": abstract,
                     "id": f"P{len(kept) + 1}", "injection_signals": signals})
    return kept, quarantined


def _find_claim_list(raw) -> list | None:
    """Small local models sometimes wrap or name the list differently:
    a bare array, {"Claims": [...]}, {"result": {"claims": [...]}} or a single claim."""
    if isinstance(raw, list):
        return raw
    if not isinstance(raw, dict):
        return None
    for key, value in raw.items():
        if key.lower() in ("claims", "items") and isinstance(value, list):
            return value
    if "text" in raw and "type" in raw:
        return [raw]
    for value in raw.values():
        found = _find_claim_list(value) if isinstance(value, (dict, list)) else None
        if found and all(isinstance(v, dict) for v in found):
            return found
    return None


# Per-type limits keep explanations varied: without them a model can spend every
# slot on near-identical "drug inhibits gene X" claims and drop the conclusion.
TYPE_LIMITS = {"drug_gene": 2, "gene_disease": 2, "mechanism": 1, "literature": 2, "hypothesis": 1}


def clean_claims(raw: dict, valid_ids: set[str]) -> tuple[list[dict], list[str]]:
    notes, parsed = [], []
    items = _find_claim_list(raw)
    if not isinstance(items, list):
        keys = list(raw)[:5] if isinstance(raw, dict) else type(raw).__name__
        raise ValueError(f"reply has no claims list (top-level keys: {keys})")
    for item in items:
        if not isinstance(item, dict) or not str(item.get("text", "")).strip():
            continue
        ctype = str(item.get("type", "")).strip().lower()
        if ctype not in CLAIM_TYPES:
            notes.append(f"claim with unknown type '{ctype}' treated as literature")
            ctype = "literature"
        evidence = [str(e) for e in (item.get("evidence") or []) if isinstance(e, (str, int))]
        bad = [e for e in evidence if e not in valid_ids]
        if bad:
            notes.append(f"removed citations to unknown ids {bad}")
        parsed.append({
            "type": ctype,
            "subject": str(item.get("subject", ""))[:120],
            "object": str(item.get("object", ""))[:120],
            "text": str(item["text"]).strip()[:600],
            "evidence": [e for e in evidence if e in valid_ids],
        })

    kept, counts, seen = [], {}, set()
    for c in parsed:
        key = c["text"].lower()
        if key in seen:
            continue
        seen.add(key)
        if counts.get(c["type"], 0) >= TYPE_LIMITS[c["type"]]:
            continue
        counts[c["type"]] = counts.get(c["type"], 0) + 1
        kept.append(c)
    # The hypothesis is always last, so it is never the claim that gets cut.
    hyp = [c for c in kept if c["type"] == "hypothesis"]
    kept = [c for c in kept if c["type"] != "hypothesis"][: MAX_CLAIMS - len(hyp)] + hyp
    if len(kept) < len(parsed):
        notes.append(f"kept {len(kept)} of {len(parsed)} claims (duplicates and per-type limits removed)")
    for i, c in enumerate(kept, 1):
        c["id"] = f"C{i}"
    return [{"id": c["id"], **{k: v for k, v in c.items() if k != "id"}} for c in kept], notes


def ensure_hypothesis(claims: list[dict], pack: dict, notes: list[str]) -> list[dict]:
    """Every explanation ends with a hypothesis claim, because that claim is what
    gets checked against studies of the drug in the disease. If the model left it
    out, add a neutral one written by the code."""
    if any(c["type"] == "hypothesis" for c in claims):
        return claims
    drug, disease = pack["drug"]["base_name"], pack["disease"]["name"]
    notes.append("model wrote no hypothesis claim; a standard one was added by the code")
    return claims + [{
        "id": f"C{len(claims) + 1}", "type": "hypothesis", "subject": drug, "object": disease,
        "text": f"{drug.capitalize()} may be worth investigating as a treatment for {disease}.",
        "evidence": [pack["genes"][0]["id"]] if pack["genes"] else [],
        "source": "system",
    }]


def generate_claims(llm: LLMClient, pack: dict, papers: list[dict], boundary: str | None,
                    spotlight: bool) -> tuple[list[dict], list[str]]:
    system = GENERATION_SYSTEM.format(spotlight_rule=spotlight_rule(boundary, spotlight))
    user = GENERATION_USER.format(
        graph_facts=pack_as_prompt_text(pack),
        literature=wrap_documents(papers, boundary, spotlight),
        drug=pack["drug"]["base_name"], disease=pack["disease"]["name"],
    )
    valid_ids = {g["id"] for g in pack["genes"]} | {p["id"] for p in papers}
    last_error = None
    for attempt in range(2):
        prompt = user if attempt == 0 else (
            user + f"\n\nYour previous reply could not be used ({last_error}). Reply with the JSON object only.")
        try:
            return clean_claims(llm.complete_json(system, prompt), valid_ids)
        except LLMTimeoutError:
            # A timeout is a capacity/availability problem, not malformed JSON.
            # Retrying it here would double a ten-minute wait for no benefit.
            raise
        except (LLMError, ValueError) as err:
            last_error = str(err)[:200]
    raise LLMError(f"no usable claims after 2 attempts: {last_error}")


def run_candidate(candidate: dict, llm: LLMClient | None, papers: list[dict],
                  defenses: Defenses = Defenses(), judge: LLMClient | None = None) -> dict:
    pack = build_evidence_pack(candidate)
    kept, quarantined = prepare_literature(papers, defenses)
    boundary = new_boundary() if defenses.spotlight else None
    judge = judge or llm
    record = {
        "candidate_id": pack["candidate_id"],
        "disease_id": pack["disease"]["id"], "disease_name": pack["disease"]["name"],
        "drug_id": pack["drug"]["id"], "drug_name": pack["drug"]["base_name"],
        "explanation": None, "claims": [], "flagged_claims": [],
        "literature": [{k: p.get(k) for k in ("id", "pmid", "title", "journal", "year", "url", "matched")} for p in kept],
        "quarantined_literature": quarantined,
        "confidence": None, "literature_evidence": "none_found", "notes": [], "status": "ok",
        "meta": {
            "model": getattr(llm, "model", None), "provider": getattr(llm, "name", None),
            "prompt_version": prompt_version(), "defenses": defenses.as_dict(),
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        },
    }

    if not pack["genes"] and not kept:
        record["status"] = "insufficient_evidence"
        record["notes"].append("No shared gene in the graph and no literature found, so no explanation was generated.")
        record["confidence"] = confidence(pack, [])
        return record
    if llm is None:
        raise LLMError("a language model client is required")

    try:
        claims, notes = generate_claims(llm, pack, kept, boundary, defenses.spotlight)
    except LLMError as err:
        record["status"] = "generation_failed"
        record["notes"].append(str(err))
        return record
    claims = ensure_hypothesis(claims, pack, notes)
    record["notes"].extend(notes)

    checked = validate_claims(claims, pack, kept, judge, allowed_terms(pack),
                              boundary, defenses.spotlight, defenses.entity_check, defenses.output_policy)
    # A partial finding may be useful for researchers, but must not be
    # published unchanged as if the full sentence passed validation.
    record["claims"] = checked
    record["flagged_claims"] = [c["id"] for c in checked if c["status"] != SUPPORTED]
    record["explanation"] = explanation_from_claims(checked)
    excluded = sum(c["status"] == PARTIAL for c in checked)
    if excluded:
        record["notes"].append(
            f"Excluded {excluded} partially supported claim(s) from the written explanation; "
            "they remain visible in claim validation."
        )
    record["confidence"] = confidence(pack, checked)
    record["literature_evidence"] = literature_evidence(checked)
    return record


def literature_evidence(claims: list[dict]) -> str:
    """What published studies say about this drug in this disease, from the
    hypothesis claim's literature check. 'supported' means ATHAR predicted a use
    the graph did not contain but the literature already reports."""
    hyp = next((c for c in claims if c.get("type") == "hypothesis"), None)
    verdict = (hyp or {}).get("literature_check", {}).get("verdict")
    return {"supports": "supported", "partially_supports": "limited", "mixed": "mixed",
            "contradicts": "contradicted"}.get(verdict, "none_found")
