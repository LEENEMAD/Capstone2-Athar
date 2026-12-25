
from pathlib import Path

from src.phase5.literature import (
    PubMedClient,
    build_queries,
    retrieve_for_pack,
)

BASE = Path("experiments/losartan_obesity_test")
CACHE = BASE / "enhanced_retrieval_cache"

TARGET_PMID = "42875491"

# Minimal controlled test of Losartan-obesity retrieval.
# No manually supplied papers or PMIDs are used in searching.
pack = {
    "drug": {
        "base_name": "Losartan",
    },
    "disease": {
        "name": "obesity",
    },
    "genes": [],
}

client = PubMedClient(
    cache_dir=CACHE,
    offline=False,
)

queries = build_queries(pack)

print("ATHAR - Enhanced PubMed Retrieval Test")
print("=" * 60)

print("\nGenerated queries:")
for query in queries:
    print(f"\n{query['id']} ({query['kind']})")
    print(query["term"])

print("\nSearching PubMed...")

papers = retrieve_for_pack(
    client,
    pack,
    max_papers=12,
)

print("\n" + "=" * 60)
print("SELECTED PAPERS:", len(papers))

for i, paper in enumerate(papers, 1):
    pmid = str(paper["pmid"])

    print(f"\nP{i}: PMID {pmid}")
    print("TITLE:", paper["title"])
    print("YEAR:", paper.get("year"))
    print("MATCHED:", paper.get("matched"))

print("\n" + "=" * 60)

selected_pmids = {
    str(paper["pmid"])
    for paper in papers
}

# Check retrieval independently of final ranking.
exploratory_queries = [
    q for q in queries
    if q["kind"] == "drug_mechanism"
]

exploratory_pmids = set()

for query in exploratory_queries:
    exploratory_pmids.update(
        str(pmid)
        for pmid in client.search(
            query["term"],
            query["retmax"],
        )
    )

print(
    "2026 STUDY FOUND BY EXPLORATORY SEARCH:",
    TARGET_PMID in exploratory_pmids,
)

print(
    "2026 STUDY INCLUDED IN FINAL 12:",
    TARGET_PMID in selected_pmids,
)

if TARGET_PMID in selected_pmids:
    print("\nSUCCESS: Recent study selected automatically.")
elif TARGET_PMID in exploratory_pmids:
    print("\nPARTIAL: Study retrieved but excluded by ranking.")
else:
    print("\nNOT FOUND: Search expansion needs improvement.")
