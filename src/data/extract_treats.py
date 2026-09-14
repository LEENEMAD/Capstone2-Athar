import bz2
import csv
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

    output_path = (
        project_root
        / "data"
        / "processed"
        / "treats_edges.csv"
    )

    print("ATHAR - Extract Treatment Relationships")
    print("---------------------------------------")

    # -------------------------------------------------
    # Step 1: Build a lookup for node names
    # -------------------------------------------------

    print("\nReading Compound and Disease names...")

    node_names = {}

    with bz2.open(graph_path, "rb") as file:

        for node in ijson.items(file, "nodes.item"):

            if node["kind"] in {"Compound", "Disease"}:

                key = (
                    node["kind"],
                    str(node["identifier"])
                )

                node_names[key] = node["name"]

    print(
        f"Compound/Disease nodes loaded: "
        f"{len(node_names):,}"
    )

    # -------------------------------------------------
    # Step 2: Extract Compound -> treats -> Disease
    # -------------------------------------------------

    print("\nExtracting treatment relationships...")

    treatment_edges = []

    with bz2.open(graph_path, "rb") as file:

        for edge in ijson.items(file, "edges.item"):

            if (
                edge["source_id"][0] == "Compound"
                and edge["target_id"][0] == "Disease"
                and edge["kind"] == "treats"
            ):

                compound_id = str(edge["source_id"][1])
                disease_id = str(edge["target_id"][1])

                compound_name = node_names.get(
                    ("Compound", compound_id),
                    "Unknown"
                )

                disease_name = node_names.get(
                    ("Disease", disease_id),
                    "Unknown"
                )

                treatment_edges.append(
                    (
                        compound_id,
                        compound_name,
                        disease_id,
                        disease_name
                    )
                )

    # -------------------------------------------------
    # Step 3: Save to CSV
    # -------------------------------------------------

    with open(
        output_path,
        "w",
        newline="",
        encoding="utf-8"
    ) as file:

        writer = csv.writer(file)

        writer.writerow(
            [
                "compound_id",
                "compound_name",
                "disease_id",
                "disease_name"
            ]
        )

        writer.writerows(treatment_edges)

    print(
        f"\nTreatment relationships found: "
        f"{len(treatment_edges):,}"
    )

    print("\nSaved to:")
    print(output_path)


if __name__ == "__main__":
    main()