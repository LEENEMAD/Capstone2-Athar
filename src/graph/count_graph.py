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

    print("Analyzing Hetionet Knowledge Graph...")
    print("This may take a little time because the graph is large.\n")

    # --------------------------------
    # Count nodes
    # --------------------------------
    node_counts = Counter()
    total_nodes = 0

    with bz2.open(graph_path, "rb") as file:
        for node in ijson.items(file, "nodes.item"):
            node_counts[node["kind"]] += 1
            total_nodes += 1

    print("NODE COUNTS")
    print("-----------")

    for kind, count in sorted(node_counts.items()):
        print(f"{kind}: {count:,}")

    print(f"\nTotal nodes: {total_nodes:,}")

    # --------------------------------
    # Count edges
    # --------------------------------
    edge_counts = Counter()
    total_edges = 0

    with bz2.open(graph_path, "rb") as file:
        for edge in ijson.items(file, "edges.item"):

            source_type = edge["source_id"][0]
            target_type = edge["target_id"][0]
            relationship = edge["kind"]

            edge_counts[
                (source_type, relationship, target_type)
            ] += 1

            total_edges += 1

    print("\nRELATIONSHIP COUNTS")
    print("-------------------")

    for (source, relation, target), count in sorted(edge_counts.items()):
        print(
            f"{source} --[{relation}]--> {target}: {count:,}"
        )

    print(f"\nTotal relationships: {total_edges:,}")


if __name__ == "__main__":
    main()