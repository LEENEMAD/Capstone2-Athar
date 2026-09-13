import json
from pathlib import Path


def main():
    project_root = Path(__file__).resolve().parents[2]

    metagraph_path = (
        project_root
        / "data"
        / "raw"
        / "hetionet-v1.0-metagraph.json"
    )

    print("Loading ATHAR Knowledge Graph structure...")

    with open(metagraph_path, "r", encoding="utf-8") as file:
        metagraph = json.load(file)

    print("\nMetagraph loaded successfully!")

    # Print node types
    print("\nNODE TYPES")
    print("----------")

    for node_type in metagraph["metanode_kinds"]:
        print("-", node_type)

    # Print relationship definitions
    print("\nRELATIONSHIP TYPES")
    print("------------------")

    for source, target, relation, direction in metagraph["metaedge_tuples"]:
        print(f"{source} --[{relation}]--> {target}")

    # Print abbreviations
    print("\nABBREVIATIONS")
    print("-------------")

    for kind, abbreviation in metagraph["kind_to_abbrev"].items():
        print(f"{kind} = {abbreviation}")


if __name__ == "__main__":
    main()