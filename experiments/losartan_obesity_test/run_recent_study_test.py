
import json
from pathlib import Path

from src.phase5.llm import client_from_env
from src.phase5.guards import Defenses
from src.phase5.pipeline import run_candidate

BASE = Path("experiments/losartan_obesity_test")
OLD = BASE / "phase5_results"
CACHE = BASE / "expanded_search_cache/papers"
NEW = BASE / "recent_study_phase5_results"

NEW.mkdir(parents=True, exist_ok=True)

# Load the same Losartan candidate used in the original test.
candidate = json.loads(
    (BASE / "input.json").read_text(encoding="utf-8")
)[0]

# Load the original seven paper references and their cached abstracts.
old_record = json.loads(
    (OLD / "candidates/EFO_0001073__CHEMBL191.json")
    .read_text(encoding="utf-8")
)

papers = []
used = set()

for ref in old_record["literature"]:
    pmid = str(ref["pmid"])
    cache_path = OLD / "cache/papers" / f"{pmid}.json"

    if not cache_path.exists():
        raise FileNotFoundError(cache_path)

    paper = json.loads(cache_path.read_text(encoding="utf-8"))
    paper["matched"] = ref.get("matched") or []
    papers.append(paper)
    used.add(pmid)

# Rank additional papers by relevant metabolic terminology.
TERMS = (
    "losartan",
    "brown adipose",
    "brown fat",
    "browning",
    "brown adipocyte",
    "thermogenesis",
    "energy expenditure",
    "obesity",
    "metabolic",
)

def relevance(paper):
    title = paper["title"].lower()
    abstract = paper["abstract"].lower()

    # Prefer studies whose titles discuss the target drug.
    score = 5 if "losartan" in title else 0

    for term in TERMS:
        score += 3 * title.count(term)
        score += abstract.count(term)

    return score

extra = []

for path in CACHE.glob("*.json"):
    paper = json.loads(path.read_text(encoding="utf-8"))
    pmid = str(paper["pmid"])

    if pmid in used:
        continue

    # Require direct mention of Losartan in the paper's
    # title or abstract before adding it.
    content = (
        paper["title"] + " " + paper["abstract"]
    ).lower()

    if "losartan" not in content:
        continue

    paper["matched"] = ["mechanism_search"]
    extra.append(paper)

extra.sort(
    key=lambda paper: (-relevance(paper), str(paper["pmid"]))
)

# Curated experiment: explicitly include the 2026 paper.
# This is NOT an automatic retrieval benchmark.
recent_pmid = "42875491"

recent_path = CACHE / f"{recent_pmid}.json"
recent = json.loads(recent_path.read_text(encoding="utf-8"))
recent["matched"] = ["curated_mechanism_study"]

other_extra = [
    paper for paper in extra
    if str(paper["pmid"]) != recent_pmid
]

papers.extend(other_extra[:4])
papers.append(recent)

print("ATHAR - Expanded Losartan Phase 5 experiment")
print("Papers selected:", len(papers))

for paper in papers:
    print(paper["pmid"], "|", paper["title"])

found_recent = any(
    str(p["pmid"]) == "42875491" for p in papers
)

print("Recent brown-fat study included:", found_recent)

# Save the selected literature for reproducibility.
(NEW / "selected_papers.json").write_text(
    json.dumps(papers, indent=2, ensure_ascii=False),
    encoding="utf-8",
)

# Run the existing Phase 5 pipeline without modifying it.
llm = client_from_env()
defenses = Defenses()

print("\nLLM:", llm.name, llm.model)
print("Running Phase 5 with expanded literature...\n")

record = run_candidate(
    candidate=candidate,
    llm=llm,
    papers=papers,
    defenses=defenses,
)

result_file = NEW / "EFO_0001073__CHEMBL191.json"

result_file.write_text(
    json.dumps(record, indent=2, ensure_ascii=False),
    encoding="utf-8",
)

print("\nEXPERIMENT RESULTS")
print("Status:", record["status"])
print("Confidence:", record["confidence"])
print("Literature evidence:", record["literature_evidence"])
print("Claims:")

for claim in record["claims"]:
    print(
        claim["id"],
        "|",
        claim["status"],
        "|",
        claim["text"],
    )
    print("  Reason:", claim["reason"])

print("\nSaved to:", result_file)
