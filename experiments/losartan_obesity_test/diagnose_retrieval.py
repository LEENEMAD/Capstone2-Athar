
import json
from pathlib import Path

BASE = Path(
    "experiments/losartan_obesity_test"
    "/sentence_judge_results"
)

TARGET = "42875491"

search_dir = BASE / "cache" / "search"
paper_dir = BASE / "cache" / "papers"
candidate_path = (
    BASE / "candidates"
    / "EFO_0001073__CHEMBL191.json"
)

print("ATHAR - Retrieval Diagnosis")
print("=" * 60)

found_in_search = False

for path in sorted(search_dir.glob("*.json")):
    data = json.loads(path.read_text(encoding="utf-8"))

    term = data.get("term", "")
    pmids = [str(p) for p in data.get("pmids", [])]

    found = TARGET in pmids
    found_in_search |= found

    print("\nQUERY:", term)
    print("RESULT COUNT:", len(pmids))
    print("2026 STUDY FOUND:", found)

cached = (paper_dir / f"{TARGET}.json").exists()

record = json.loads(
    candidate_path.read_text(encoding="utf-8")
)

selected = any(
    str(p.get("pmid")) == TARGET
    for p in record.get("literature", [])
)

print("\n" + "=" * 60)
print("SUMMARY")
print("FOUND IN PUBMED SEARCH CACHE:", found_in_search)
print("ABSTRACT CACHED:", cached)
print("IN FINAL SELECTED PAPERS:", selected)
print("TOTAL SELECTED:", len(record.get("literature", [])))
