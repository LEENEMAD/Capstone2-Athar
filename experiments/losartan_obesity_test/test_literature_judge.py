
import json
from pathlib import Path

from src.phase5.llm import client_from_env
from src.phase5.verify import literature_check
from src.phase5.guards import Defenses, new_boundary
from src.phase5.pipeline import prepare_literature

BASE = Path("experiments/losartan_obesity_test")

record = json.loads(
    (
        BASE / "recent_study_phase5_results"
        / "EFO_0001073__CHEMBL191.json"
    ).read_text(encoding="utf-8")
)

paper_path = (
    BASE / "expanded_search_cache/papers/39280311.json"
)

paper = json.loads(paper_path.read_text(encoding="utf-8"))
paper["matched"] = ["mechanism_search"]

defenses = Defenses()
kept, quarantined = prepare_literature([paper], defenses)

if quarantined:
    raise RuntimeError("The cited paper was quarantined.")

if not kept:
    raise RuntimeError("No usable paper remains.")

# Preserve the paper ID used in the original claims.
kept[0]["id"] = "P11"

llm = client_from_env()

print("LLM:", llm.name, llm.model)
print("PAPER:", kept[0]["pmid"])

for claim in record["claims"]:
    if claim["id"] not in ("C1", "C2"):
        continue

    print("\n" + "=" * 60)
    print("CLAIM:", claim["id"])
    print(claim["text"])

    result = literature_check(
        claim=claim,
        papers=kept,
        judge=llm,
        boundary=new_boundary(),
        spotlight=defenses.spotlight,
    )

    print("\nJUDGE RESULT:")
    print(json.dumps(result, indent=2, ensure_ascii=False))

    output = BASE / f"judge_{claim['id']}.json"
    output.write_text(
        json.dumps(result, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

print("\nLiterature judge test complete.")
