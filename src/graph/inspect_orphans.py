import bz2
import ijson
from pathlib import Path
from collections import Counter


def main():

    project_root = Path(__file__).resolve().parents[2]

    graph_path = (
        project_root
        / "data"
        / "raw"
        / "hetionet-v1.0.json.bz2"
    )

    print("ATHAR - Orphan Node Analysis")
    print("-----------------------------")

    # ------------------------------------------------
    # Load all nodes
    # ------------------------------------------------

    nodes = {}

    print("\nReading nodes...")

    with bz2.open(graph_path, "rb") as file:

        for node in ijson.items(file, "nodes.item"):

            key = (
                node["kind"],
                str(node["identifier"])
            )

            nodes[key] = node["name"]

    print(f"Nodes loaded: {len(nodes):,}")

    # ------------------------------------------------
    # Find nodes referenced by relationships
    # ------------------------------------------------

    referenced_nodes = set()

    print("Reading relationships...")

    with bz2.open(graph_path, "rb") as file:

        for edge in ijson.items(file, "edges.item"):

            source = (
                edge["source_id"][0],
                str(edge["source_id"][1])
            )

            target = (
                edge["target_id"][0],
                str(edge["target_id"][1])
            )

            referenced_nodes.add(source)
            referenced_nodes.add(target)

    # ------------------------------------------------
    # Find orphan nodes
    # ------------------------------------------------

    orphan_nodes = set(nodes.keys()) - referenced_nodes

    orphan_counts = Counter(
        kind for kind, identifier in orphan_nodes
    )

    print("\nORPHAN NODE COUNTS")
    print("------------------")

    for kind, count in sorted(orphan_counts.items()):
        print(f"{kind}: {count:,}")

    print(f"\nTotal orphan nodes: {len(orphan_nodes):,}")

    # ------------------------------------------------
    # Show some examples
    # ------------------------------------------------

    print("\nEXAMPLE ORPHAN NODES")
    print("--------------------")

    for node_key in sorted(orphan_nodes)[:20]:

        kind, identifier = node_key
        name = nodes[node_key]

        print(
            f"{kind} | {identifier} | {name}"
        )


if __name__ == "__main__":
    main()