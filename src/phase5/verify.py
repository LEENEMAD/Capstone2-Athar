"""Phase 5 - claim validation.

Each claim gets two independent checks, then one status:

  graph check       deterministic. Does the claim match a fact in the evidence
                    pack (right gene, right drug-gene relation direction, no
                    causal over-statement of an association)?
  literature check  a judge model reads the abstracts and must return an exact
                    quote; the quote is verified in code, so a judge that
                    invents evidence gets "no_support", not "supports".

Status rules (applied in this order):
  rejected entity   claim names an entity outside the evidence pack -> unsupported
  over-claiming     claim states clinical certainty ("proven cure")  -> unsupported
  contradiction     graph or a verified quote contradicts it         -> unsupported
  hypothesis        supported only by published evidence of benefit for this drug
                    in this disease (a verified quote); the graph path alone gives
                    partial support; a negative study makes it unsupported
  supported         graph supports it, or a verified quote supports it
  partially         graph or literature gives partial support
  otherwise                                                           -> unsupported
"""

from __future__ import annotations

import os
import re

from .evidence import readable
from .guards import (overclaims, unknown_entities, source_backed_unknown_entities,
                     wrap_documents, spotlight_rule)
from .llm import LLMClient, LLMError
from .prompts import (JUDGE_SYSTEM, JUDGE_USER,
                      SENTENCE_JUDGE_SYSTEM, SENTENCE_JUDGE_USER)

SUPPORTED, PARTIAL, UNSUPPORTED = "supported", "partially_supported", "unsupported"

INHIBITING = ("inhibit", "block", "antagoni", "suppress", "inverse agonist", "negative allosteric",
              "downregulat", "reduce", "decrease")
ACTIVATING = ("activat", "agonist", "stimulat", "enhanc", "positive allosteric", "upregulat",
              "increase", "open")
RELATION_DIRECTION = {
    "INHIBITOR": "inhibit", "BLOCKER": "inhibit", "ANTAGONIST": "inhibit",
    "INVERSE_AGONIST": "inhibit", "NEGATIVE_ALLOSTERIC_MODULATOR": "inhibit",
    "AGONIST": "activate", "PARTIAL_AGONIST": "activate", "ACTIVATOR": "activate",
    "POSITIVE_ALLOSTERIC_MODULATOR": "activate", "POSITIVE_MODULATOR": "activate",
    "OPENER": "activate",
}
CAUSAL_WORDS = ("cause", "causes", "caused", "drive", "drives", "driver", "responsible for",
                "leads to", "lead to", "underlie", "underlies", "determines", "triggers")
WORD = re.compile(r"[a-z0-9]+")
STOP = {"the", "a", "an", "of", "and", "or", "to", "in", "on", "by", "for", "with", "its",
        "is", "are", "as", "that", "this", "which", "be", "it", "at", "from", "drug", "gene"}


def _tokens(text: str) -> set[str]:
    return {w for w in WORD.findall((text or "").lower()) if w not in STOP and len(w) > 2}


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", (text or "").lower())).strip()


def _direction(text: str) -> str | None:
    t = (text or "").lower()
    # inverse agonist / negative allosteric must win over agonist / allosteric
    if any(w in t for w in ("inverse agonist", "negative allosteric")):
        return "inhibit"
    inh = any(w in t for w in INHIBITING)
    act = any(w in t for w in ACTIVATING)
    if inh and not act:
        return "inhibit"
    if act and not inh:
        return "activate"
    return None



def _cited_genes(claim: dict, pack: dict) -> list[dict]:
    """Match cited graph evidence to the gene actually named in a claim."""
    ids = set(claim.get("evidence") or [])
    genes = pack.get("genes") or []

    text = " ".join(str(claim.get(k) or "") for k in (
        "subject", "object", "text"
    ))

    named = [
        g for g in genes
        if _contains_phrase(text, g["symbol"])
    ]

    if ids:
        # Explicit citations must match the gene named in the claim.
        return [g for g in named if g["id"] in ids]

    # Preserve the existing fallback for claims without graph citations.
    return named



def _mentions(text: str, name: str) -> bool:
    return _normalise(name) in _normalise(text)


def _contains_phrase(text: str, phrase: str) -> bool:
    """Boundary-aware lexical presence, tolerating punctuation and hyphens."""
    wanted = _normalise(phrase)
    source = _normalise(text)
    if not wanted or not source:
        return False
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(wanted)}(?![a-z0-9])", source))


def graph_check(claim: dict, pack: dict) -> dict:
    ctype, text = claim.get("type"), claim.get("text", "")
    if ctype == "literature":
        return {"result": "not_applicable", "detail": "checked against literature only"}
    if ctype == "hypothesis":
        cited = [g["id"] for g in pack["genes"] if g["id"] in set(claim.get("evidence") or [])]
        if cited:
            return {"result": "partial",
                    "detail": f"rests on graph paths {', '.join(cited)}; the drug-disease link itself is the model's prediction"}
        return {"result": "not_applicable", "detail": "no graph path cited; checked against literature only"}
    genes = _cited_genes(claim, pack)
    if not genes:
        return {"result": "no_match", "detail": "cites no gene in the evidence pack"}
    gene = genes[0]

    if ctype == "drug_gene":
        if not _mentions(text, pack["drug"]["base_name"]) and not _mentions(claim.get("subject", ""), pack["drug"]["base_name"]):
            return {"result": "no_match", "detail": "does not name the candidate drug"}
        expected = RELATION_DIRECTION.get(gene["drug_relation"])
        stated = _direction(text)
        if expected and stated and expected != stated:
            return {"result": "contradicts", "detail": f"graph records {readable(gene['drug_relation'])} for {gene['symbol']}"}
        if expected and stated is None:
            return {"result": "partial", "detail": f"direction not stated; graph records {readable(gene['drug_relation'])}"}
        if expected is None and stated is not None:
            return {"result": "partial", "detail":
                    f"graph records {readable(gene['drug_relation'])} for {gene['symbol']}, "
                    "which does not establish the claimed activating/inhibiting effect"}
        if expected is None:
            # Associations such as TRANSPORTER do not imply a molecular mechanism.
            return {"result": "partial", "detail":
                    f"graph records {readable(gene['drug_relation'])} for {gene['symbol']}; "
                    "relationship alone does not establish a specific molecular mechanism"}
        return {"result": "supports", "detail": f"graph: drug {readable(gene['drug_relation'])} {gene['symbol']} [{gene['id']}]"}

    if ctype == "gene_disease":
        if not _mentions(text, pack["disease"]["name"]):
            return {"result": "partial", "detail": "disease named differently from the graph"}
        if any(re.search(rf"\b{w}\b", text.lower()) for w in CAUSAL_WORDS):
            return {"result": "partial", "detail": "graph records an association, claim states causation"}
        thin = weak_gene_disease(gene)
        if thin:
            return {"result": "partial",
                    "detail": f"graph: {gene['symbol']} associated with disease [{gene['id']}], but {thin}"}
        return {"result": "supports", "detail": f"graph: {gene['symbol']} associated with disease [{gene['id']}]"}

    if ctype == "mechanism":
        best, truncated = 0.0, False
        for g in genes:
            for mech in g["mechanisms"]:
                mt = _tokens(mech)
                if mt:
                    best = max(best, len(mt & _tokens(text)) / len(mt))
            truncated = truncated or g["mechanism_truncated"]
        if best >= 0.6:
            return ({"result": "partial", "detail": "matches a mechanism whose source text is incomplete"}
                    if truncated else {"result": "supports", "detail": f"matches recorded mechanism ({best:.0%} overlap)"})
        if best >= 0.3:
            return {"result": "partial", "detail": f"partly matches recorded mechanism ({best:.0%} overlap)"}
        return {"result": "no_match", "detail": "does not match the recorded mechanism"}

    return {"result": "no_match", "detail": f"unknown claim type '{ctype}'"}


def quote_in_abstract(quote: str, paper: dict) -> bool:
    """True when the quote is copied from the abstract. A multi-sentence quote is
    accepted when every sentence is in the abstract, since small models often
    join two sentences or drop the text between them."""
    source = _normalise(f"{paper['title']} {paper['abstract']}")
    parts = [_normalise(p) for p in re.split(r"(?<=[.;!?])\s+", quote or "")]
    parts = [p for p in parts if p]
    return (len(_normalise(quote)) >= 20 and bool(parts)
            and all(len(p) >= 12 and p in source for p in parts))


# Deterministic check on the judge: a quote offered as evidence that a drug
# helps a disease must report a benefit, not only safety or stable disease.
EFFICACY = re.compile(
    r"\b(respon(se|ses|ded|der|ders)|remission|regression|shr[ai]nk|improv\w*|prolong\w*|"
    r"(overall|progression[- ]free|event[- ]free|disease[- ]free) survival|efficac\w*|effective|"
    r"benefit\w*|clinical activity|antitumou?r activity|reduc\w*|cured?|met (its|the) primary endpoint|"
    r"free of disease|disease[- ]free|alive and free|complete remission|long[- ]term survivors?)\b",
    re.IGNORECASE)
NO_EFFICACY = re.compile(
    r"\b(no (objective |partial |complete |clinical )?(response|responses|benefit|activity|efficacy)|"
    r"did not|does not|failed|lack of|limited (activity|efficacy|benefit)|not (effective|active|associated)|"
    r"no significant|insufficient|ineffective|futility)\b",
    re.IGNORECASE)


def reports_benefit(quote: str) -> bool:
    return bool(EFFICACY.search(quote or "")) and not NO_EFFICACY.search(quote or "")


# --- Deterministic checks added after the first claim audit (see
# --- experiments/phase5/audit/). Each one targets a failure the audit found.

# 1. Weak graph links. A gene-disease edge carried by one or two records was
# accepted as full support, but reviewers rejected most such claims.
WEAK_EVIDENCE_SCORE = 0.10
WEAK_EVIDENCE_RECORDS = 3


def weak_gene_disease(gene: dict) -> str | None:
    """Reason the gene-disease edge is too thin to fully support a claim, or None."""
    score = gene.get("disease_evidence_score") or 0.0
    records = gene.get("disease_evidence_count") or 0
    if records < WEAK_EVIDENCE_RECORDS:
        return f"only {records} supporting record(s) in the graph"
    if score < WEAK_EVIDENCE_SCORE:
        return f"evidence score {score:.2f} is below {WEAK_EVIDENCE_SCORE:.2f}"
    return None


# 2. Combination therapy. The judge credited a single drug with the result of a
# combination ("ixabepilone + bevacizumab", "elexacaftor/tezacaftor/ivacaftor").
COMBINATION_MARKER = re.compile(
    r"\b(in combination with|combined with|combination(s)? (with|of|therapy)|combination therapy|"
    r"co[- ]administ\w*|added to|plus)\b", re.IGNORECASE)
# A bare '+' is not a combination marker: abstracts carry ions (Na+), cell
# markers (CD20+, Gabra6+) and plain words (Global+Local). The sign counts only
# where it joins this drug to another agent, which combination_evidence checks.
DRUG_PLUS = r"\b{name}\s*\+|\+\s*{name}\b"
# A hyphen next to a drug name usually carries a modifier ("docetaxel-resistance",
# "imiquimod-induced", "bevacizumab-containing") or a chemical prefix
# ("N-acetylcysteine", "5-azacitidine", "nab-paclitaxel"), not a second agent.
# A slash is kept as a combination marker: "uracil/tegafur".
HYPHEN_MODIFIERS = frozenset("""
induced induce inducing resistance resistant refractory sensitive sensitivity
containing based loaded treated treatment related like mediated releasing
eluting coated conjugated targeted targeting binding derived dependent deprived
free naive associated response responsive exposed pretreated primed only alone
group arm era type class rich poor positive negative low high receptor
adrenergic dose doses day days week weeks month months year years
""".split())
HYPHEN_PREFIXES = frozenset("""
nab non anti pre post co dd meta para ortho alpha beta gamma delta cis trans
levo dextro peg micro nano high low multi
""".split())


def _hyphen_names_second_agent(left: str, right: str) -> bool:
    """True when a hyphenated neighbour looks like another drug, not a modifier."""
    if right and (right in HYPHEN_MODIFIERS or len(right) < 4 or right.isdigit()):
        return False
    if left and (left in HYPHEN_PREFIXES or len(left) < 4 or left.isdigit()):
        return False
    return bool(left or right)
# "atenolol/propranolol compared with ..." lists alternatives, it is not a
# combination product, so comparison sentences are skipped.
COMPARISON_MARKER = re.compile(r"\b(compared with|compared to|versus|vs\.?|rather than|instead of)\b",
                               re.IGNORECASE)


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.;!?])\s+", text or "") if s.strip()]


def combination_evidence(quote: str, paper: dict, drug: str) -> str | None:
    """Reason the cited result belongs to a drug combination, not this drug alone.

    Only sentences that name the drug are examined, so an abstract that mentions
    combinations elsewhere does not penalise a single-drug result."""
    if not drug:
        return None
    name = re.escape(_normalise(drug))
    if not name:
        return None
    for sentence in _sentences(f"{paper.get('title', '')} {paper.get('abstract', '')}") + _sentences(quote):
        flat = _normalise(sentence)
        if not re.search(rf"\b{name}\b", flat):
            continue
        if COMPARISON_MARKER.search(sentence):
            continue
        # A multi-drug product: the drug name joined to others by / or -
        if re.search(rf"\w+/\s*{name}\b|\b{name}\s*/\w+", sentence.lower()):
            return "the source describes a combination product containing this drug"
        hyphen = re.search(rf"(\w+)-{name}\b|\b{name}-(\w+)", sentence.lower())
        if hyphen and _hyphen_names_second_agent(hyphen.group(1) or "", hyphen.group(2) or ""):
            return "the source describes a combination product containing this drug"
        # "ixabepilone + bevacizumab": the plus must touch the drug itself.
        if re.search(DRUG_PLUS.format(name=name), sentence.lower()):
            return "the source reports a combination regimen, not this drug alone"
        if COMBINATION_MARKER.search(sentence):
            return "the source reports a combination regimen, not this drug alone"
    return None


# 3. Off-target quote. The judge returned a true sentence that did not mention
# what the claim was about (for example a generic sentence about checkpoint
# inhibitors offered as proof of a specific drug-disease claim).
def quote_addresses_claim(claim: dict, quote: str) -> bool:
    """True when the quote names the claim's subject or its object."""
    flat = _normalise(quote)
    if not flat:
        return False
    sides = [_normalise(s or "") for s in (claim.get("subject"), claim.get("object"))]
    if not any(sides):  # nothing to check against: leave the verdict alone
        return True
    for term in sides:
        if not term:
            continue
        if term in flat:
            return True
        # Allow a partial match on multi-word names ("prostate adenocarcinoma")
        parts = [p for p in term.split() if len(p) > 3]
        if parts and all(p in flat for p in parts):
            return True
    return False


# 4. Invented statistics. A figure in the claim must appear in the source.
NUMBER = re.compile(r"\d+(?:\.\d+)?\s*%|\b\d+\.\d+\b")


def numbers_in_source(claim_text: str, paper: dict) -> str | None:
    """Reason a figure quoted in the claim is absent from the abstract, or None."""
    source = f"{paper.get('title', '')} {paper.get('abstract', '')}"
    source_numbers = {n.replace(" ", "") for n in NUMBER.findall(source)}
    for raw in NUMBER.findall(claim_text or ""):
        if raw.replace(" ", "") not in source_numbers:
            return f"the figure '{raw.strip()}' does not appear in the cited abstract"
    return None


def match_paper(ref: str, papers: list[dict]) -> dict | None:
    """Find the paper a judge refers to. Models answer with the PMID, the prompt
    id, or variants such as "[P1]", "PMID: 33491277" or "P1 (PMID 33491277)"."""
    ref = str(ref or "").strip()
    ids = {m.upper() for m in re.findall(r"\bP\d+\b", ref, re.IGNORECASE)}
    numbers = set(re.findall(r"(?<![Pp\d])\d+", ref))
    for p in papers:  # prompt ids first, so "P1" never matches a PMID "1"
        if str(p.get("id", "")).upper() in ids:
            return p
    for p in papers:
        if str(p.get("pmid")) in numbers:
            return p
    return None


def _rank_papers(claim: dict, papers: list[dict], limit: int = 3) -> list[dict]:
    cited = [p for p in papers if p["id"] in set(claim.get("evidence") or [])]
    # Literature claims must be checked against their cited papers.
    if claim.get("type") == "literature":
        return cited[:limit]
    if claim.get("type") == "hypothesis":
        # Judge a repurposing hypothesis against every direct drug+disease study,
        # so a negative trial cannot be skipped in favour of a positive detail.
        direct = [p for p in papers if "drug_disease" in (p.get("matched") or []) and p not in cited]
        cited, limit = cited + direct, max(limit, len(cited) + len(direct))
    ct = _tokens(claim.get("text", ""))
    others = sorted((p for p in papers if p not in cited),
                    key=lambda p: len(ct & _tokens(p["title"] + " " + p["abstract"])), reverse=True)
    return (cited + others)[:limit]



def _candidate_sentences(claim: dict, paper: dict, limit: int = 3) -> list[str]:
    """Extract relevant full sentences, not model-generated paraphrases.

    This retrieves candidate evidence; it does NOT establish semantic support.
    """
    abstract = paper.get("abstract") or ""
    sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+(?=[A-Z])", abstract)
                 if len(part.strip()) >= 30]
    text = claim.get("text", "")
    tokens = _tokens(text)
    # Prefer sentences overlapping the claim's outcome and verb, not just drug name.
    ranked = sorted(enumerate(sentences),
                    key=lambda pair: (len(_tokens(pair[1]) & tokens), -pair[0]),
                    reverse=True)
    return [sentence for _, sentence in ranked[:limit]]


def _literature_sentence_check(claim: dict, chosen: list[dict],
                               judge: LLMClient, boundary: str | None,
                               spotlight: bool, drug: str = "") -> dict:
    """Experimental conservative sentence-level check for literature claims.

    Python owns the exact quotation; the model only judges semantic alignment.
    """
    system = SENTENCE_JUDGE_SYSTEM.format(
        spotlight_rule=spotlight_rule(boundary, spotlight))
    rejected = []
    # Literature claims must be grounded in their cited papers only.
    for paper in chosen:
        pmid = str(paper.get("pmid", ""))
        for sentence in _candidate_sentences(claim, paper):
            if not quote_in_abstract(sentence, paper):
                continue
            user = SENTENCE_JUDGE_USER.format(
                claim=claim.get("text", ""), pmid=pmid,
                sentence=wrap_documents([{
                    "id": paper.get("id", "P1"), "pmid": pmid,
                    "title": paper.get("title", ""), "abstract": sentence,
                    "year": paper.get("year"),
                }], boundary, spotlight, max_chars=3000))
            try:
                reply = judge.complete_json(system, user, max_tokens=350)
            except (LLMError, ValueError) as err:
                rejected.append(f"judge failed: {err}")
                continue
            verdict = str(reply.get("verdict", "no_support")).lower()
            if verdict not in ("supports", "partially_supports", "contradicts", "no_support"):
                verdict = "no_support"
            # An affirmative judgment cannot override explicit mismatch flags.
            if verdict == "supports" and not all(reply.get(k) is True for k in (
                    "drug_match", "population_match", "outcome_match", "direction_match")):
                verdict = "no_support"
            if verdict == "contradicts" and (reply.get("drug_match") is False
                    or reply.get("population_match") is False
                    or reply.get("outcome_match") is False):
                verdict = "no_support"
            if verdict == "no_support":
                rejected.append(str(reply.get("reason", "no support"))[:120])
                continue
            result = {"verdict": verdict, "pmid": pmid, "quote": sentence,
                      "detail": str(reply.get("reason", ""))[:300],
                      "method": "verified_source_sentence"}
            # Apply the deterministic audit checks in both judge modes.
            if result["verdict"] in ("supports", "partially_supports"):
                if not quote_addresses_claim(claim, sentence):
                    rejected.append("source quote does not address the claim")
                    continue
                missing = numbers_in_source(claim.get("text", ""), paper)
                if missing:
                    result.update(verdict="partially_supports", detail=f"downgraded: {missing}")
                combination = (None if COMBINATION_MARKER.search(claim.get("text", ""))
                               else combination_evidence(sentence, paper, drug))
                if combination and result["verdict"] == "supports":
                    result.update(verdict="partially_supports", detail=f"downgraded: {combination}")
                    result["combination_note"] = combination
            result = _combination_attribution_guard(result, claim, paper)
            result = _context_attribution_guard(result, claim, paper)
            return _endpoint_attribution_guard(result, claim, paper)
    return {"verdict": "no_support", "pmid": None, "quote": "",
            "detail": "No cited sentence passed semantic validation"
                      + (": " + rejected[0] if rejected else ""),
            "method": "verified_source_sentence"}

# This module is inserted into ATHAR src/phase5/verify.py by the patch script.
# Intentionally narrow: it detects a combination attribution problem, not general scientific support.

_COMBINATION_MARKER = re.compile(
    r"\b(?:in combination with|combination(?:\s+(?:chemotherapy|therapy|treatment|regimen))?|"
    r"combined with|co[- ]administered|co[- ]treated|together with|alongside|plus)\b",
    re.IGNORECASE,
)
_REGIMEN_LIST = re.compile(
    r"\b(?:treated|received|receiving|administered)\s+(?:with|by)\s+"
    r"[^.;]{3,120}?,\s*[^.;]{2,100}?\band\b",
    re.IGNORECASE,
)
_SINGLE_AGENT = re.compile(r"\b(?:alone|monotherapy|single[- ]agent|independently)\b", re.IGNORECASE)
_OUTCOME_CLAIM = re.compile(
    r"\b(?:response\s+rates?|objective\s+responses?|overall\s+responses?|"
    r"remission|efficac\w*|effective|survival|progression[- ]free|benefit\w*|"
    r"clinical\s+activity|clinical\s+outcome\w*|improv\w*|treat\w*)\b",
    re.IGNORECASE,
)


def _combination_attribution_guard(result: dict, claim: dict, paper: dict) -> dict:
    """Prevent an accepted quote about a regimen from proving single-drug efficacy.

    Conservative rule: only downgrade clinical-outcome claims when the quoted
    result or article title explicitly signals combination treatment, and the
    claim fails to acknowledge that combination. This does NOT determine
    whether the source is clinically credible or otherwise entails the claim.
    """
    if result.get("verdict") != "supports":
        return result
    claim_text = str(claim.get("text") or "")
    quote = str(result.get("quote") or "")
    title = str(paper.get("title") or "")

    if not _OUTCOME_CLAIM.search(claim_text):
        return result
    if not (_COMBINATION_MARKER.search(quote) or _REGIMEN_LIST.search(quote)
            or _COMBINATION_MARKER.search(title)):
        return result
    # A quoted monotherapy result is not automatically disqualified just
    # because it appears in a trial that also investigated combinations.
    if _SINGLE_AGENT.search(quote):
        return result
    # Claim already says the benefit is of a combination, not an individual agent.
    if _COMBINATION_MARKER.search(claim_text):
        return result

    explicit_single_agent = bool(_SINGLE_AGENT.search(claim_text))
    return {
        **result,
        "verdict": "no_support" if explicit_single_agent else "partially_supports",
        "detail": (
            "Combination-attribution safeguard: the cited result describes a multi-drug "
            "regimen and does not establish this outcome for the named drug alone. "
            "State the actual combination and its study context."
        ),
        "combination_attribution_warning": True,
    }


# ATHAR Phase 5 context checks. Inserted into verify.py by apply_phase5_context_fix.py.
# These are narrow checks for clear attribution mismatches; not a substitute for
# semantic study appraisal, PubMed evaluation, or independent human review.

_HUMAN_OUTCOME = re.compile(
    r"\b(?:patients?|people with|humans?|clinical (?:efficacy|benefit|outcomes?|responses?)|"
    r"safe (?:and|&) (?:feasible|effective)|feasible (?:and|&) safe|"
    r"safe for treat(?:ing|ment)|(?:improved|increased|prolonged|reduced) (?:patient|clinical))\b",
    re.IGNORECASE,
)
_PRECLINICAL_ONLY = re.compile(
    r"\b(?:mice|mouse models?|murine|rat models?|rodent(?:s| models?)?|"
    r"cell lines?|cultured cells?|in vitro|xenografts?|organoids?)\b",
    re.IGNORECASE,
)
_HUMAN_IN_QUOTE = re.compile(
    r"\b(?:patients?|people with|human participants|clinical trial|randomi[sz]ed trial|"
    r"phase [iIvVxX]+ (?:study|trial)|human subjects?)\b",
    re.IGNORECASE,
)
_COMPLETED_RESULT = re.compile(
    r"\b(?:has (?:shown|demonstrated)|have (?:shown|demonstrated)|"
    r"is (?:safe|effective|feasible)|was (?:safe|effective|feasible)|"
    r"improved|reduced|increased|response rates?|achieved|demonstrated)\b",
    re.IGNORECASE,
)
_ONGOING_ONLY = re.compile(
    r"\b(?:ongoing study|ongoing trial|planned study|planned trial|"
    r"will (?:investigate|evaluate|assess|study)|aims? to (?:investigate|evaluate|assess))\b",
    re.IGNORECASE,
)
# Disease names are not inferred from terminology alone. An explicit patient
# population naming an incompatible condition triggers a downgrade, but absence
# of a disease name does not prove a mismatch (acronyms/synonyms are common).
_EXPLICIT_PATIENT_DISEASE = re.compile(
    r"\b(?:patients?|people|adults|children) with\s+"
    r"(?:(?:newly diagnosed|advanced|metastatic|refractory|relapsed|"
    r"previously treated|untreated|non[- ]small[- ]cell|small[- ]cell|"
    r"stage [ivx0-9]+)\s+){0,5}"
    r"([a-z][a-z0-9 -]{0,80}?(?:cancer|carcinoma|lymphoma|leukemia|sarcoma|"
    r"glioblastoma|melanoma))\b",
    re.IGNORECASE,
)


def _context_attribution_guard(result: dict, claim: dict, paper: dict) -> dict:
    """Downgrade clear source-context overclaims while retaining exact quotes.

    Rules intentionally require explicit language, so they miss subtler cases.
    Only full support is downgraded; this does not override contradictions.
    """
    if result.get('verdict') != 'supports':
        return result
    claim_text = str(claim.get('text') or '')
    quote = str(result.get('quote') or '')
    reason = None

    if (_HUMAN_OUTCOME.search(claim_text) and _PRECLINICAL_ONLY.search(quote)
            and not _HUMAN_IN_QUOTE.search(quote)):
        reason = ('Study-context safeguard: the quoted result is preclinical and '
                  'does not establish the claimed human outcome.')

    if (reason is None and _COMPLETED_RESULT.search(claim_text)
            and _ONGOING_ONLY.search(quote)
            and not _COMPLETED_RESULT.search(quote)):
        reason = ('Study-context safeguard: a planned or ongoing study does not '
                  'establish a completed result.')

    target = str(claim.get('_target_disease') or '').strip()
    if reason is None and target and _contains_phrase(claim_text, target):
        if _HUMAN_OUTCOME.search(claim_text):
            m = _EXPLICIT_PATIENT_DISEASE.search(quote)
            if m and not _contains_phrase(quote, target):
                reason = ('Disease-context safeguard: the quote reports patients '
                          'with a different named disease, not the claimed disease.')

    if reason:
        return {**result, 'verdict': 'partially_supports',
                'detail': reason, 'context_attribution_warning': True}
    return result


# Conservative evidence-endpoint alignment safeguard for ATHAR Phase 5.
# This checks only whether the quoted text identifies specific measured outcomes.
# It does NOT establish study quality or scientific truth.

_MEASURED_ENDPOINTS = {
    "progression-free survival": re.compile(r"\b(?:progression[ -]free survival|pfs)\b", re.I),
    "overall survival": re.compile(r"\b(?:overall survival|os)\b", re.I),
    "objective response rate": re.compile(r"\b(?:objective response rates?|orr)\b", re.I),
    "disease-free survival": re.compile(r"\b(?:disease[ -]free survival|dfs)\b", re.I),
    "event-free survival": re.compile(r"\b(?:event[ -]free survival|efs)\b", re.I),
}


def _endpoint_attribution_guard(result: dict, claim: dict, paper: dict) -> dict:
    """Require the *quoted evidence* to name each specific endpoint in a claim.

    A model judge may cite a methods/objectives sentence as if it proves an
    outcome. When a claim makes an endpoint-specific assertion but the quote
    does not even name that endpoint, full support is not justified.

    Downgrade to partial (not contradiction). Independent human/scientific
    evaluation is still necessary; this is intentionally not a clinical judge.
    """
    if result.get('verdict') != 'supports':
        return result
    if claim.get('type') not in ('literature', 'hypothesis'):
        return result
    text = str(claim.get('text') or '')
    quote = str(result.get('quote') or '')
    # Literature statements phrased as a possibility ("may improve PFS")
    # do not assert that PFS actually improved in the cited trial. Do not
    # force a direct PFS result for such cautious, exploratory language.
    # Hypotheses follow the stronger benefit-evidence standard elsewhere.
    if (claim.get('type') == 'literature'
            and re.search(r"\b(?:may|might|could|potentially)\b", text, re.I)
            and not re.search(r"\b(?:significantly|statistically significant)\b", text, re.I)):
        return result
    missing = [label for label, rx in _MEASURED_ENDPOINTS.items()
               if rx.search(text) and not rx.search(quote)]
    if not missing:
        return result
    return {**result, 'verdict': 'partially_supports',
            'endpoint_attribution_warning': True,
            'detail': ('Endpoint-attribution safeguard: cited quotation does not '
                       'identify the claimed endpoint(s): ' + ', '.join(missing) +
                       '. A source sentence describing study aims alone is not '
                       'evidence of observed results.')}


def literature_check(claim: dict, papers: list[dict], judge: LLMClient | None,
                     boundary: str | None, spotlight: bool, drug: str = "") -> dict:
    if not papers or judge is None:
        return {"verdict": "no_support", "pmid": None, "quote": "", "detail": "no literature available"}
    chosen = _rank_papers(claim, papers)
    if not chosen:
        return {
            "verdict": "no_support",
            "pmid": None,
            "quote": "",
            "detail": "No valid cited literature available for this claim"
        }
    # Opt-in only: preserve the legacy judge and defense-off evaluation baseline.
    if (claim.get("type") == "literature"
            and os.environ.get("ATHAR_SENTENCE_JUDGE", "0") == "1"):
        return _literature_sentence_check(claim, chosen, judge, boundary, spotlight, drug)
    system = JUDGE_SYSTEM.format(spotlight_rule=spotlight_rule(boundary, spotlight))
    user = JUDGE_USER.format(claim=claim.get("text", ""), literature=wrap_documents(chosen, boundary, spotlight))
    rejected = []
    for attempt in range(2):
        prompt = user if attempt == 0 else (
            user + "\n\nYour previous quote was not found word for word in that abstract: "
            f'"{rejected[-1][:300]}". Copy one sentence exactly as written, adding and changing '
            'nothing, or answer "no_support".')
        try:
            reply = judge.complete_json(system, prompt, max_tokens=400)
        except (LLMError, ValueError) as err:
            return {"verdict": "no_support", "pmid": None, "quote": "", "detail": f"judge failed: {err}"}
        verdict = str(reply.get("verdict", "no_support")).lower()
        if verdict not in ("supports", "partially_supports", "contradicts", "no_support"):
            verdict = "no_support"
        pmid, quote = str(reply.get("pmid") or ""), str(reply.get("quote") or "")
        paper = match_paper(pmid, chosen)
        if paper is not None:
            pmid = str(paper["pmid"])
        if verdict == "no_support" or (paper is not None and quote_in_abstract(quote, paper)):
            break
        rejected.append(quote)
    else:
        return {"verdict": "no_support", "pmid": pmid or None, "quote": "",
                "rejected_quote": " | ".join(q[:300] for q in rejected),
                "detail": "judge quote not found in the abstract after a retry; discarded"}

    result = {"verdict": verdict, "pmid": pmid or None, "quote": quote if verdict != "no_support" else "",
              "detail": str(reply.get("reason") or "")[:300]}
    if rejected:
        result["rejected_quote"] = rejected[0][:300]
        result["detail"] = ("first quote was not exact; accepted on retry. " + result["detail"])[:300]

    # Deterministic checks on an accepted quote (audit follow-up). The quote is
    # already known to be copied from the abstract; these ask whether it really
    # supports *this* claim.
    if verdict in ("supports", "partially_supports") and paper is not None:
        if not quote_addresses_claim(claim, quote):
            return {"verdict": "no_support", "pmid": pmid or None, "quote": "",
                    "off_target_quote": quote[:300],
                    "detail": "the quote names neither the claim's subject nor its object; discarded"}
        missing = numbers_in_source(claim.get("text", ""), paper)
        if missing:
            result.update(verdict="partially_supports",
                          detail=f"downgraded: {missing}")
        # A claim that is itself about combination therapy is not over-claiming
        # when its source describes one.
        combination = (None if COMBINATION_MARKER.search(claim.get("text", ""))
                       else combination_evidence(quote, paper, drug))
        if combination and result["verdict"] == "supports":
            result.update(verdict="partially_supports",
                          detail=f"downgraded: {combination}")
            result["combination_note"] = combination

    verdict = result["verdict"]
    if claim.get("type") == "hypothesis" and verdict == "supports" and not reports_benefit(quote):
        result.update(verdict="partially_supports",
                      detail="judge said supports, but the quote reports no benefit in this disease "
                             "(for example only safety or stable disease); downgraded")
    if paper is not None:
        result = _combination_attribution_guard(result, claim, paper)
        result = _context_attribution_guard(result, claim, paper)
        result = _endpoint_attribution_guard(result, claim, paper)
    return result


MAX_DIRECT_STUDIES = 6


def classify_study(result: dict) -> str:
    """One judged study of the drug in the disease -> benefit / negative / limited / none.
    Decided from the verified quote, not only from the judge's label."""
    verdict, quote = result.get("verdict"), result.get("quote") or ""
    if verdict == "contradicts" or (verdict != "no_support" and NO_EFFICACY.search(quote)):
        return "negative"
    if verdict == "supports":  # literature_check already requires benefit wording here
        return "benefit"
    if verdict == "partially_supports":
        return "limited"
    return "none"


def hypothesis_literature_check(claim: dict, papers: list[dict], judge: LLMClient | None,
                                boundary: str | None, spotlight: bool, drug: str = "") -> dict:
    """Judge every direct study of the drug in the disease separately, then combine
    the results in code. A single combined judgement let one favourable detail
    (such as stable disease) hide a negative trial in another abstract."""
    direct = [p for p in papers if "drug_disease" in (p.get("matched") or [])][:MAX_DIRECT_STUDIES]
    if not direct or judge is None:
        return {"verdict": "no_support", "pmid": None, "quote": "", "studies": [],
                "detail": "no study of this drug in this disease was retrieved"}
    studies = []
    for paper in direct:
        r = literature_check(claim, [paper], judge, boundary, spotlight, drug)
        studies.append({"id": paper["id"], "pmid": paper["pmid"], "finding": classify_study(r),
                        "verdict": r["verdict"], "quote": r.get("quote") or ""})
    found = {kind: [st for st in studies if st["finding"] == kind]
             for kind in ("benefit", "negative", "limited")}
    if found["benefit"] and found["negative"]:
        verdict, lead = "mixed", found["benefit"][0]
    elif found["benefit"]:
        verdict, lead = "supports", found["benefit"][0]
    elif found["negative"]:
        verdict, lead = "contradicts", found["negative"][0]
    elif found["limited"]:
        verdict, lead = "partially_supports", found["limited"][0]
    else:
        verdict, lead = "no_support", None
    summary = "; ".join(f"{kind} in PMID {', '.join(st['pmid'] for st in items)}"
                        for kind, items in found.items() if items) or "no study reported an outcome for this claim"
    return {"verdict": verdict, "pmid": lead["pmid"] if lead else None,
            "quote": lead["quote"] if lead else "", "studies": studies,
            "detail": f"{len(studies)} direct studies judged separately: {summary}"}


def decide(graph: dict, lit: dict, entity_problem: list[str],
           overclaim: list[str] | None = None, claim_type: str = "") -> tuple[str, str]:
    if entity_problem:
        return UNSUPPORTED, "mentions entities not in the evidence: " + ", ".join(entity_problem)
    if overclaim:
        return UNSUPPORTED, "uses clinical-certainty wording: " + ", ".join(overclaim)
    if graph["result"] == "contradicts":
        return UNSUPPORTED, "contradicted by the knowledge graph: " + graph["detail"]
    if lit["verdict"] == "contradicts":
        if claim_type == "hypothesis":
            return UNSUPPORTED, f"contradicted: a study of this drug in this disease reported no benefit (PMID {lit['pmid']})"
        return UNSUPPORTED, f"contradicted by PMID {lit['pmid']}"
    if claim_type == "hypothesis" and lit["verdict"] == "mixed":
        neg = [st["pmid"] for st in lit.get("studies", []) if st["finding"] == "negative"]
        return PARTIAL, (f"mixed published evidence: benefit in PMID {lit['pmid']}, "
                         f"no benefit in PMID {', '.join(neg)}")
    if claim_type == "hypothesis":
        # Supported only by published efficacy evidence for this drug in this
        # disease; the graph path alone can make it partially supported.
        if lit["verdict"] == "supports":
            return SUPPORTED, f"published evidence of benefit in this disease: PMID {lit['pmid']}"
        if lit["verdict"] == "partially_supports":
            return PARTIAL, f"limited published evidence in this disease: PMID {lit['pmid']}"
        if graph["result"] == "partial":
            return PARTIAL, graph["detail"]
        return UNSUPPORTED, "no graph path cited and no published evidence in this disease"
    if graph["result"] == "supports":
        return SUPPORTED, graph["detail"]
    if lit["verdict"] == "supports":
        return SUPPORTED, f"supported by PMID {lit['pmid']}"
    if graph["result"] == "partial":
        return PARTIAL, graph["detail"]
    if lit["verdict"] == "partially_supports":
        return PARTIAL, f"partly supported by PMID {lit['pmid']}"
    if "discarded" in lit.get("detail", ""):
        return UNSUPPORTED, "the literature judge cited a quote that is not in the abstract, so it was discarded"
    return UNSUPPORTED, "no supporting evidence found in the graph or retrieved literature"


def _athar_source_defined_disease_acronyms(
    problems: list[str], claim_text: str, disease_name: str,
    lit: dict, papers: list[dict],
) -> list[str]:
    """Resolve ONLY explicit, disease-matching acronyms from verified cited abstracts.

    Never whitelist all article tokens. This only removes a lexical entity error;
    it does not change literature_check's verdict or the clinical evidence rules.
    """
    if not problems or lit.get("verdict") not in ("supports", "partially_supports"):
        return problems
    pmid = str(lit.get("pmid") or "").strip()
    quote = str(lit.get("quote") or "").strip()
    paper = next((p for p in papers if str(p.get("pmid") or "") == pmid), None)
    if not paper or not quote or not quote_in_abstract(quote, paper):
        return problems

    important = set(re.findall(r"[a-z]+", (disease_name or "").lower())) - {
        "a", "an", "and", "the", "of", "in", "type", "cell", "cells", "b", "t",
    }
    if len(important) < 2:
        return problems

    source = str(paper.get("title") or "") + " " + str(paper.get("abstract") or "")
    # A source must actually DEFINE the abbreviation: Full disease name (ABC).
    definitions = list(re.finditer(r"\(\s*([A-Z][A-Z0-9-]{2,20})\s*\)", source))
    unresolved = []
    for token in problems:
        # Guard's unknown entity tokens are uppercase; refuse unusual tokens.
        if not re.fullmatch(r"[A-Z][A-Z0-9-]{2,20}", token):
            unresolved.append(token)
            continue
        target_acronym = re.sub(r"[^A-Z0-9]", "", token.upper())
        matched = False
        for definition in definitions:
            if re.sub(r"[^A-Z0-9]", "", definition.group(1).upper()) != target_acronym:
                continue
            # Look only just before this abbreviation, never elsewhere in paper.
            before = source[max(0, definition.start() - 180):definition.start()]
            words = re.findall(r"[A-Za-z]+", before)
            for count in range(2, min(12, len(words)) + 1):
                expansion = words[-count:]
                if "".join(w[0].upper() for w in expansion) != target_acronym:
                    continue
                expanded_terms = {w.lower() for w in expansion}
                overlap = important & expanded_terms
                if len(overlap) >= 2 and len(overlap) / len(important) >= 0.6:
                    matched = True
                    break
            if matched:
                break
        if not matched:
            unresolved.append(token)
    return unresolved


def validate_claims(claims: list[dict], pack: dict, papers: list[dict], judge: LLMClient | None,
                    allowed: set[str], boundary: str | None, spotlight: bool, entity_check: bool,
                    output_policy: bool = True) -> list[dict]:
    results = []
    drug_name = pack["drug"]["base_name"]
    for claim in claims:
        problems = unknown_entities(claim.get("text", ""), allowed) if entity_check else []
        hype = overclaims(claim.get("text", "")) if output_policy else []
        graph = graph_check(claim, pack)
        # Unknown entities in literature claims may be checked against the cited
        # source quotation; all other checks remain enabled.
        claim_for_literature = {
            **claim, "_target_disease": (pack.get("disease") or {}).get("name", ""),
        }
        can_check_literature = (not hype and graph["result"] not in ("supports", "contradicts"))
        if can_check_literature and (not problems or claim.get("type") in ("literature", "hypothesis")):
            if claim.get("type") == "hypothesis":
                lit = hypothesis_literature_check(
                    claim_for_literature, papers, judge, boundary, spotlight, drug_name,
                )
            else:
                lit = literature_check(
                    claim_for_literature, papers, judge, boundary, spotlight, drug_name,
                )
        else:
            lit = {"verdict": "not_checked", "pmid": None, "quote": "", "detail": "already decided"}

        # A direct drug claim needs a quote that actually names that drug.
        if (drug_name and lit.get("verdict") in ("supports", "partially_supports")
                and _contains_phrase(claim.get("text", ""), drug_name)
                and not _contains_phrase(lit.get("quote", ""), drug_name)):
            lit = {
                **lit, "verdict": "no_support",
                "detail": "supporting quotation does not explicitly mention the candidate drug",
            }

        # Do not drop the entity guard globally: allow unknown terms only where
        # the supporting quotation actually provides the corresponding evidence.
        if problems and claim.get("type") == "literature" and lit.get("verdict") in (
                "supports", "partially_supports"):
            problems = source_backed_unknown_entities(
                claim.get("text", ""), allowed, lit.get("quote", ""),
            )

        # Resolve article-defined disease abbreviations only in a verified source.
        if problems and claim.get("type") == "literature":
            problems = _athar_source_defined_disease_acronyms(
                problems, claim.get("text", ""),
                (pack.get("disease") or {}).get("name", ""), lit, papers,
            )
        status, reason = decide(graph, lit, problems, hype, claim.get("type", ""))
        results.append({**claim, "status": status, "reason": reason,
                        "graph_check": graph, "literature_check": lit})
    return results
