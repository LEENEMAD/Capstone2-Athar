import bz2
import json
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

    metagraph_path = (
        project_root
        / "data"
        / "raw"
        / "hetionet-v1.0-metagraph.json"
    )

    print("ATHAR - Hetionet Graph Integrity Check")
    print("---------------------------------------")

    # ==========================================
    # Load valid relationship structure
    # ==========================================

    with open(metagraph_path, "r", encoding="utf-8") as file:
        metagraph = json.load(file)

    valid_relationships = set()

    for source, target, relation, direction in metagraph["metaedge_tuples"]:
        valid_relationships.add(
            (source, relation, target)
        )

    # ==========================================
    # Check nodes
    # ==========================================

    print("\nChecking nodes...")

    node_ids = set()

    duplicate_nodes = 0
    missing_identifier = 0
    missing_kind = 0
    missing_name = 0

    node_type_counts = Counter()

    with bz2.open(graph_path, "rb") as file:

        for node in ijson.items(file, "nodes.item"):

            kind = node.get("kind")
            identifier = node.get("identifier")
            name = node.get("name")

            if kind is None:
                missing_kind += 1

            if identifier is None:
                missing_identifier += 1

            if not name:
                missing_name += 1

            node_key = (kind, str(identifier))

            if node_key in node_ids:
                duplicate_nodes += 1
            else:
                node_ids.add(node_key)

            node_type_counts[kind] += 1

    print("Nodes checked:", len(node_ids))
    print("Duplicate nodes:", duplicate_nodes)
    print("Missing node kinds:", missing_kind)
    print("Missing identifiers:", missing_identifier)
    print("Missing names:", missing_name)

    # ==========================================
    # Check edges
    # ==========================================

    print("\nChecking relationships...")

    total_edges = 0

    invalid_source = 0
    invalid_target = 0
    invalid_relationship = 0
    self_loops = 0

    referenced_nodes = set()

    with bz2.open(graph_path, "rb") as file:

        for edge in ijson.items(file, "edges.item"):

            total_edges += 1

            source_type = edge["source_id"][0]
            source_identifier = str(edge["source_id"][1])

            target_type = edge["target_id"][0]
            target_identifier = str(edge["target_id"][1])

            relationship = edge["kind"]

            source_key = (
                source_type,
                source_identifier
            )

            target_key = (
                target_type,
                target_identifier
            )

            # Check source exists
            if source_key not in node_ids:
                invalid_source += 1

            # Check target exists
            if target_key not in node_ids:
                invalid_target += 1

            # Check relationship matches metagraph
            relationship_key = (
                source_type,
                relationship,
                target_type
            )

            if relationship_key not in valid_relationships:
                invalid_relationship += 1

            # Check self loops
            if source_key == target_key:
                self_loops += 1

            referenced_nodes.add(source_key)
            referenced_nodes.add(target_key)

    # ==========================================
    # Orphan nodes
    # ==========================================

    orphan_nodes = node_ids - referenced_nodes

    # ==========================================
    # Results
    # ==========================================

    print("\nINTEGRITY RESULTS")
    print("-----------------")

    print(f"Total nodes: {len(node_ids):,}")
    print(f"Total relationships: {total_edges:,}")

    print(f"\nDuplicate nodes: {duplicate_nodes:,}")
    print(f"Missing identifiers: {missing_identifier:,}")
    print(f"Missing names: {missing_name:,}")

    print(f"\nInvalid source references: {invalid_source:,}")
    print(f"Invalid target references: {invalid_target:,}")
    print(f"Invalid relationship types: {invalid_relationship:,}")

    print(f"Self loops: {self_loops:,}")
    print(f"Orphan nodes: {len(orphan_nodes):,}")

    print("\nIntegrity check completed.")


if __name__ == "__main__":
    main()