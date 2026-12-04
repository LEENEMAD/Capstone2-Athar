"""
Phase 5 - literature retrieval from PubMed (NCBI E-utilities).

For each candidate it runs a few focused queries:
  Q1  drug AND disease               (direct evidence for the hypothesis)
  Q2  gene AND disease  (top genes)  (supports the disease side of a path)
  Q3  drug AND gene     (top genes)  (supports the drug side of a path)

Every response is cached on disk under experiments/phase5/cache/, so a run can
be repeated offline with identical inputs (--offline), and NCBI is not hit
twice for the same query. NCBI asks for at most 3 requests/second without an
API key and 10 with one; set NCBI_EMAIL (required by their policy) and
optionally NCBI_API_KEY.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path

try:  # safe XML parsing (defusedxml is already in requirements.txt)
    from defusedxml import ElementTree as ET
except ImportError:  # pragma: no cover
    import xml.etree.ElementTree as ET  # noqa: N817

from .evidence import ROOT

EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
CACHE_DIR = ROOT / "experiments/phase5/cache"
TOOL_NAME = "athar_capstone"


class OfflineCacheMiss(RuntimeError):
    pass


class PubMedClient:
    def __init__(self, cache_dir: Path = CACHE_DIR, offline: bool = False,
                 email: str | None = None, api_key: str | None = None, timeout: int = 30):
        self.cache_dir = Path(cache_dir)
        self.offline = offline
        self.email = email or os.environ.get("NCBI_EMAIL", "")
        self.api_key = api_key or os.environ.get("NCBI_API_KEY", "")
        self.timeout = timeout
        self.min_interval = 0.11 if self.api_key else 0.34
        self._last_call = 0.0
        (self.cache_dir / "search").mkdir(parents=True, exist_ok=True)
        (self.cache_dir / "papers").mkdir(parents=True, exist_ok=True)

    # ---- low level --------------------------------------------------------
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
            except Exception:  # network error, 429 or 5xx: back off and retry
                if attempt == 3:
                    raise
                time.sleep(2 ** attempt)
        raise RuntimeError("unreachable")

    # ---- search -----------------------------------------------------------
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
            path = self.cache_dir / "papers" / f"{pmid}.json"
            if path.exists():
                out[pmid] = json.loads(path.read_text(encoding="utf-8"))
            else:
                missing.append(pmid)
        if missing:
            raw = self._get("efetch.fcgi", {
                "db": "pubmed", "id": ",".join(missing), "retmode": "xml", "rettype": "abstract",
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
        title = "".join(article.find(".//ArticleTitle").itertext()).strip() \
            if article.find(".//ArticleTitle") is not None else ""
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


def build_queries(pack: dict, top_genes: int = 3) -> list[dict]:
    drug, disease = pack["drug"]["base_name"], pack["disease"]["name"]
    queries = [{"id": "Q1", "kind": "drug_disease", "term": f"{_q(drug)} AND {_q(disease)}", "retmax": 5}]
    for g in pack["genes"][:top_genes]:
        gene = f"({_q(g['symbol'])} OR {_q(g['name'])})" if g["name"] else _q(g["symbol"])
        queries.append({"id": f"Q2-{g['id']}", "kind": "gene_disease", "gene": g["id"],
                        "term": f"{gene} AND {_q(disease)}", "retmax": 2})
        queries.append({"id": f"Q3-{g['id']}", "kind": "drug_gene", "gene": g["id"],
                        "term": f"{_q(drug)} AND {gene}", "retmax": 2})
    return queries


def retrieve_for_pack(client: PubMedClient, pack: dict, max_papers: int = 12) -> list[dict]:
    """Ordered, de-duplicated papers for one candidate, each tagged with the
    query kinds that found it. Ids P1, P2, ... are assigned later, after the
    injection guard has run."""
    found: dict[str, dict] = {}
    for q in build_queries(pack):
        for pmid in client.search(q["term"], q["retmax"]):
            entry = found.setdefault(pmid, {"pmid": pmid, "matched": []})
            entry["matched"].append(q["kind"])
    papers = client.fetch(list(found)[:max_papers * 2]) if found else {}
    out = []
    for pmid, meta in found.items():
        if pmid in papers:
            out.append({**papers[pmid], "matched": sorted(set(meta["matched"]))})
        if len(out) >= max_papers:
            break
    return out
