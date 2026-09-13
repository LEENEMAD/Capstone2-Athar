import bz2
import ijson
from pathlib import Path


def main():
    project_root = Path(__file__).resolve().parents[2]

    graph_path = (
        project_root
        / "data"
        / "raw"
        / "hetionet-v1.0.json.bz2"
    )

    print("Inspecting full Hetionet graph...")
    print("File:", graph_path)

    # Read all top-level keys
    with bz2.open(graph_path, "rb") as file:
        parser = ijson.parse(file)

        print("\nTOP-LEVEL SECTIONS")
        print("------------------")

        for prefix, event, value in parser:
            if prefix == "" and event == "map_key":
                print("-", value)

    # Read only the first node
    with bz2.open(graph_path, "rb") as file:
        nodes = ijson.items(file, "nodes.item")

        first_node = next(nodes)

        print("\nFIRST NODE")
        print("----------")
        print(first_node)

    # Read only the first edge
    with bz2.open(graph_path, "rb") as file:
        edges = ijson.items(file, "edges.item")

        first_edge = next(edges)

        print("\nFIRST EDGE")
        print("----------")
        print(first_edge)


if __name__ == "__main__":
    main()