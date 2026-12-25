"""Phase 5 literature retrieval from PubMed (NCBI E-utilities).

Searches direct drug-disease evidence, gene-path evidence, and an additional
bounded exploratory search. Searches and abstracts are cached for offline reuse.

The exploratory retrieval is *not* a direct clinical-efficacy study. Downstream
hypothesis validation must continue to distinguish 'drug_disease' papers from
'drug_mechanism' papers.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

try:
    from defusedxml import ElementTree as ET
except ImportError:  # pragma: no cover
    import xml.etree.ElementTree as ET  # noqa: N817

from .evidence import ROOT

EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
CACHE_DIR = ROOT / "experiments/phase5/cache"
TOOL_NAME = "athar_capstone"

# Focused mechanism expansions. They are transparent retrieval heuristics,
# not evidence that the drug has an effect on any of these mechanisms.
DISEASE_MECHANISMS = {
    "obesity": (
        "brown adipose", "brown fat", "adipocyte", "thermogenesis",
        "adipose browning", "energy expenditure",
    ),
}


class OfflineCacheMiss(RuntimeError):
    pass


class PubMedClient:
    def __init__(self, cache_dir: Path = CACHE_DIR, offline: bool = False,
                 email: str | None = None, api_key: str | None = None,
                 timeout: int = 30):
        self.cache_dir = Path(cache_dir)
        self.offline = offline
        self.email = email or os.environ.get("NCBI_EMAIL", "")
        self.api_key = api_key or os.environ.get("NCBI_API_KEY", "")
        self.timeout = timeout
        self.min_interval = 0.11 if self.api_key else 0.34
        self._last_call = 0.0
        (self.cache_dir / "search").mkdir(parents=True, exist_ok=True)
        (self.cache_dir / "papers").mkdir(parents=True, exist_ok=True)

    def _get(self, endpoint: str, params: dict) -> bytes:
        if self.offline:
            raise OfflineCacheMiss(f"{endpoint} {params}")
        if not self.email:
            raise RuntimeError("Set NCBI_EMAIL before calling PubMed (NCBI usage policy).")
        params = {**params, "tool": TOOL_NAME, "email": self.email}
        if self.api_key:
            params["api_key"] = self.api_key
        url = f"{EUTILS}/{endpoint}?{urllib.parse.urlencode(params)}"
        for attempt in range(4):
            wait = self.min_interval - (time.monotonic() - self._last_call)
            if wait > 0:
                time.sleep(wait)
            self._last_call = time.monotonic()
            try:
                with urllib.request.urlopen(url, timeout=self.timeout) as resp:
                    return resp.read()
            except Exception:
                if attempt == 3:
                    raise
                time.sleep(2 ** attempt)
        raise RuntimeError("unreachable")

    def search(self, term: str, retmax: int = 5) -> list[str]:
        key = hashlib.sha256(f"{term}|{retmax}".encode()).hexdigest()[:24]
        path = self.cache_dir / "search" / f"{key}.json"
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))["pmids"]
        raw = self._get("esearch.fcgi", {
            "db": "pubmed", "term": term, "retmax": retmax,
            "sort": "relevance", "retmode": "json",
        })
        pmids = json.loads(raw)["esearchresult"].get("idlist", [])
        path.write_text(json.dumps({"term": term, "pmids": pmids}), encoding="utf-8")
        return pmids

    def fetch(self, pmids: list[str]) -> dict[str, dict]:
        out, missing = {}, []
        for pmid in pmids:
            pmid = str(pmid)
            path = self.cache_dir / "papers" / f"{pmid}.json"
            if path.exists():
                out[pmid] = json.loads(path.read_text(encoding="utf-8"))
            else:
                missing.append(pmid)
        if missing:
            raw = self._get("efetch.fcgi", {
                "db": "pubmed", "id": ",".join(missing),
                "retmode": "xml", "rettype": "abstract",
            })
            for paper in parse_pubmed_xml(raw):
                (self.cache_dir / "papers" / f"{paper['pmid']}.json").write_text(
                    json.dumps(paper), encoding="utf-8")
                out[paper["pmid"]] = paper
        return out


def parse_pubmed_xml(raw: bytes) -> list[dict]:
    root = ET.fromstring(raw)
    papers = []
    for article in root.iter("PubmedArticle"):
        pmid = (article.findtext(".//MedlineCitation/PMID") or "").strip()
        title_node = article.find(".//ArticleTitle")
        title = "".join(title_node.itertext()).strip() if title_node is not None else ""
        abstract = " ".join(
            "".join(node.itertext()).strip() for node in article.iter("AbstractText")
        ).strip()
        year = article.findtext(".//JournalIssue/PubDate/Year") or \
            (article.findtext(".//JournalIssue/PubDate/MedlineDate") or "")[:4]
        journal = article.findtext(".//Journal/Title") or ""
        if pmid and abstract:
            papers.append({
                "pmid": pmid, "title": title, "abstract": abstract,
                "year": int(year) if year[:4].isdigit() else None,
                "journal": journal,
                "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
            })
    return papers


def _q(text: str) -> str:
    return '"' + text.replace('"', "") + '"[Title/Abstract]'


def _obesity_related(disease: str) -> bool:
    return bool(re.search(r"\bobes(?:ity|e)\b", disease, flags=re.IGNORECASE))


def build_queries(pack: dict, top_genes: int = 3) -> list[dict]:
    drug, disease = pack["drug"]["base_name"], pack["disease"]["name"]
    queries = [
        {"id": "Q1", "kind": "drug_disease",
         "term": f"{_q(drug)} AND {_q(disease)}", "retmax": 5},
        # Let PubMed expand disease names via its own term mapping, while still
        # requiring an explicit drug mention in title/abstract.
        {"id": "Q1B", "kind": "drug_disease",
         "term": f"{_q(drug)} AND ({disease})", "retmax": 8},
    ]
    for g in pack["genes"][:top_genes]:
        gene = (f"({_q(g['symbol'])} OR {_q(g['name'])})"
                if g.get("name") else _q(g["symbol"]))
        queries.append({"id": f"Q2-{g['id']}", "kind": "gene_disease", "gene": g["id"],
                        "term": f"{gene} AND {_q(disease)}", "retmax": 2})
        queries.append({"id": f"Q3-{g['id']}", "kind": "drug_gene", "gene": g["id"],
                        "term": f"{_q(drug)} AND {gene}", "retmax": 2})

    if _obesity_related(disease):
        mechanisms = DISEASE_MECHANISMS["obesity"]
        group = " OR ".join(_q(term) for term in mechanisms)
        queries.append({"id": "Q4", "kind": "drug_mechanism",
                        "term": f"{_q(drug)} AND ({group})", "retmax": 50})
    return queries


# These are screening heuristics only. Scientific validation must still check
# the cited passage, treatment, population, outcome and direction.
INTERVENTION = re.compile(
    r"\b(?:administer(?:ed|ing|ation)?|treat(?:ed|ment|ing)?|expos(?:ed|ure)|"
    r"receiv(?:ed|ing)|randomi[sz]ed|trial|compared|evaluat(?:ed|ion)|"
    r"investigat(?:ed|ion)|studied|effect(?:s)?|induc(?:ed|es)|"
    r"improv(?:ed|es)|reduc(?:ed|es|tion)|increas(?:ed|es)|"
    r"enhanc(?:ed|es)|suppress(?:ed|es)|modulat(?:ed|es))\b",
    re.IGNORECASE,
)
OBESITY_WORDS = re.compile(r"\b(?:obesity|obese|overweight)\b", re.IGNORECASE)


def _has_term(text: str, term: str) -> bool:
    """Match whole biomedical names, avoiding substrings in unrelated words."""
    if not term or not term.strip():
        return False
    return bool(re.search(r"(?<!\w)" + re.escape(term.strip()) + r"(?!\w)",
                          text or "", re.IGNORECASE))


def _disease_mentioned(text: str, disease: str) -> bool:
    if _obesity_related(disease):
        return bool(OBESITY_WORDS.search(text or ""))
    return _has_term(text, disease)


def _mechanism_mentioned(text: str, disease: str) -> bool:
    if not _obesity_related(disease):
        return False
    return any(_has_term(text, term) for term in DISEASE_MECHANISMS["obesity"])


def _direct_candidate(paper: dict, drug: str, disease: str) -> bool:
    """A *possible* drug-disease experiment, never proven clinical efficacy.

    Require drug + disease + intervention language within a sentence, or
    between the title and one intervention-containing abstract sentence.
    Broad PubMed indexing alone is not enough to call a paper a direct study.
    """
    title = paper.get("title") or ""
    abstract = paper.get("abstract") or ""
    if not (_has_term(title + " " + abstract, drug)
            and _disease_mentioned(title + " " + abstract, disease)):
        return False
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", abstract)
    if any(_has_term(sentence, drug)
           and _disease_mentioned(sentence, disease)
           and INTERVENTION.search(sentence)
           for sentence in sentences):
        return True
    # Title often names disease, while the abstract describes the experiment.
    if _has_term(title, drug) and _disease_mentioned(title, disease):
        return any(INTERVENTION.search(sentence) and _has_term(sentence, drug)
                   for sentence in sentences)
    return False


def _screen_paper(paper: dict, query_kinds: set[str],
                  drug: str, disease: str) -> dict | None:
    """Separate PubMed search hits from *candidate* evidence types.

    'matched' is consumed by the existing Phase 5 validator. Never assign its
    'drug_disease' tag solely because PubMed returned a hit for that query.
    'retrieval_matches' preserves original search provenance for auditing.
    """
    title = paper.get("title") or ""
    abstract = paper.get("abstract") or ""
    content = title + " " + abstract
    has_drug = _has_term(content, drug)
    has_disease = _disease_mentioned(content, disease)
    has_mechanism = _mechanism_mentioned(content, disease)
    # Identify direct candidates by the paper content, not only by which
    # PubMed query discovered the paper. A gene-path search may find a relevant
    # drug-disease experiment. This remains a heuristic pre-screen, not proof.
    direct = _direct_candidate(paper, drug, disease)
    mechanism = ("drug_mechanism" in query_kinds
                 and has_drug and has_mechanism)
    # Gene-path papers are useful independently of drug mention, so preserve
    # their original tags, but do not call them direct drug-disease evidence.
    # Search provenance alone is not enough to label a paper as evidence.
    # Keep a gene-disease tag only if the disease is actually mentioned, and
    # a drug-gene tag only if the candidate drug is actually mentioned.
    # The original query kinds remain available as retrieval_matches.
    graph_kinds = set()
    if "gene_disease" in query_kinds and has_disease:
        graph_kinds.add("gene_disease")
    if "drug_gene" in query_kinds and has_drug:
        graph_kinds.add("drug_gene")
    validated = set(graph_kinds)
    if direct:
        validated.add("drug_disease")
    if mechanism:
        validated.add("drug_mechanism")
    if not validated:
        # Keep both-drug-and-disease reviews as *context* only, never efficacy.
        if not (has_drug and (has_disease or has_mechanism)):
            return None
        validated.add("contextual")
    category = ("direct_candidate" if direct else
                "mechanistic_candidate" if mechanism else
                "graph_context" if graph_kinds else "contextual")
    return {**paper, "matched": sorted(validated),
            "retrieval_matches": sorted(query_kinds),
            "evidence_category": category,
            "screening_note": "heuristic pre-screen; not verified clinical evidence"}


def _paper_score(paper: dict, kinds: set[str], drug: str, disease: str) -> tuple:
    """Heuristic relevance ranking, not a drug-efficacy probability."""
    title = paper.get("title") or ""
    abstract = paper.get("abstract") or ""
    content = title + " " + abstract
    direct = int("drug_disease" in kinds)
    mechanism = int("drug_mechanism" in kinds)
    drug_title = int(_has_term(title, drug))
    drug_text = int(_has_term(content, drug))
    disease_text = int(_disease_mentioned(content, disease))
    mechanism_text = int(_mechanism_mentioned(content, disease))
    year = paper.get("year") or 0
    try:
        year = min(int(year), 2100)
    except (ValueError, TypeError):
        year = 0
    return (direct, mechanism, drug_title, drug_text,
            disease_text, mechanism_text, year)


def retrieve_for_pack(client: PubMedClient, pack: dict, max_papers: int = 12) -> list[dict]:
    """Search, audit each source, deduplicate and rank before selecting papers.

    Retains the PubMed query provenance separately from the conservative
    evidence tags used by the existing Phase 5 validator. 'drug_disease'
    denotes a possible directly relevant study, NOT proven human efficacy.
    """
    if max_papers <= 0:
        return []
    found: dict[str, set[str]] = {}
    for query in build_queries(pack):
        for pmid in client.search(query["term"], query["retmax"]):
            found.setdefault(str(pmid), set()).add(query["kind"])
    if not found:
        return []

    fetched = client.fetch(list(found))
    drug = pack["drug"]["base_name"]
    disease = pack["disease"]["name"]
    candidates = []
    for pmid, kinds in found.items():
        paper = fetched.get(pmid)
        if paper is None:
            continue
        screened = _screen_paper(paper, kinds, drug, disease)
        if screened is not None:
            candidates.append(screened)
    candidates.sort(key=lambda p: _paper_score(
        p, set(p["matched"]), drug, disease), reverse=True)

    # Preserve up to three mechanistic candidates, selecting recent ones among
    # comparably relevant studies. They cannot count as direct efficacy papers.
    mechanism_candidates = [p for p in candidates
                            if "drug_mechanism" in p["matched"]]
    mechanism_candidates.sort(
        key=lambda p: (
            int(p.get("year") or 0),
            int(_has_term(p.get("title", ""), drug)),
        ), reverse=True)
    reserve = min(3, max_papers, len(mechanism_candidates))
    # Make reserved mechanism selections first, then fill using global rank.
    # This prevents early broad search hits from crowding out recent studies.
    selected = mechanism_candidates[:reserve]
    selected_ids = {str(p["pmid"]) for p in selected}
    for paper in candidates:
        if len(selected) >= max_papers:
            break
        if str(paper["pmid"]) not in selected_ids:
            selected.append(paper)
            selected_ids.add(str(paper["pmid"]))
    selected.sort(key=lambda p: _paper_score(
        p, set(p["matched"]), drug, disease), reverse=True)
    return selected
