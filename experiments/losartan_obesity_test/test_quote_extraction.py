
import json
import re
from pathlib import Path

from src.phase5.verify import quote_in_abstract

BASE = Path("experiments/losartan_obesity_test")
paper = json.loads(
    (BASE / "expanded_search_cache/papers/39280311.json")
    .read_text(encoding="utf-8")
)

abstract = paper["abstract"]

# Split sentences without breaking decimal p-values such as p=0.002.
sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", abstract)

checks = [
    ("C1", ("losartan", "ACE2", "elevation")),
    ("C2", ("losartan", "IL-6", "reduction")),
]

for claim_id, terms in checks:
    print("\n" + "=" * 65)
    print("CLAIM:", claim_id)

    matches = [
        sentence for sentence in sentences
        if all(term.lower() in sentence.lower() for term in terms)
    ]

    if not matches:
        print("No sentence matched all search terms.")
        continue

    for sentence in matches:
        print("\nSOURCE SENTENCE:")
        print(sentence)

        print("\nEXACT QUOTE VERIFIED:",
              quote_in_abstract(sentence, paper))
        
        print("NOTE: Quote matching alone does not establish")
        print("that the sentence supports the claim.")
