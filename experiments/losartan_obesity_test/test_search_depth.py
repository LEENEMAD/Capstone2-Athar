
from pathlib import Path

from src.phase5.literature import PubMedClient

BASE = Path("experiments/losartan_obesity_test")
CACHE = BASE / "search_depth_cache"

client = PubMedClient(
    cache_dir=CACHE,
    offline=False,
)

term = (
    '"losartan"[Title/Abstract] AND '
    '("brown adipose"[Title/Abstract] OR '
    '"brown fat"[Title/Abstract] OR '
    '"adipocyte"[Title/Abstract] OR '
    '"thermogenesis"[Title/Abstract] OR '
    '"adipose browning"[Title/Abstract] OR '
    '"energy expenditure"[Title/Abstract])'
)

target = "42875491"

print("ATHAR - PubMed Search Depth Test")
print("=" * 50)

for limit in (20, 50, 100):
    pmids = [
        str(pmid)
        for pmid in client.search(term, retmax=limit)
    ]

    print(f"\nRequested results: {limit}")
    print(f"Returned results: {len(pmids)}")
    print(f"2026 study found: {target in pmids}")

    if target in pmids:
        print(f"Position: {pmids.index(target) + 1}")
