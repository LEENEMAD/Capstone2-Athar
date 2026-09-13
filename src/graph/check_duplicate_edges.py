import bz2
import ijson
import sqlite3
from pathlib import Path


def main():

    project_root = Path(__file__).resolve().parents[2]

    graph_path = (
        project_root
        / "data"
        / "raw"
        / "hetionet-v1.0.json.bz2"
    )

    database_path = (
        project_root
        / "data"
        / "processed"
        / "edge_integrity_check.db"
    )

    print("ATHAR - Duplicate Relationship Check")
    print("------------------------------------")
    print("Scanning Hetionet relationships...\n")

    # Remove an old temporary database if it exists
    if database_path.exists():
        database_path.unlink()

    connection = sqlite3.connect(database_path)
    cursor = connection.cursor()

    # Each relationship key must be unique
    cursor.execute("""
        CREATE TABLE relationships (
            source_type TEXT,
            source_id TEXT,
            relationship TEXT,
            target_type TEXT,
            target_id TEXT,
            direction TEXT,

            PRIMARY KEY (
                source_type,
                source_id,
                relationship,
                target_type,
                target_id,
                direction
            )
        )
    """)

    total_edges = 0
    duplicate_edges = 0

    with bz2.open(graph_path, "rb") as file:

        for edge in ijson.items(file, "edges.item"):

            total_edges += 1

            source_type = edge["source_id"][0]
            source_id = str(edge["source_id"][1])

            target_type = edge["target_id"][0]
            target_id = str(edge["target_id"][1])

            relationship = edge["kind"]
            direction = edge["direction"]

            try:

                cursor.execute(
                    """
                    INSERT INTO relationships
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        source_type,
                        source_id,
                        relationship,
                        target_type,
                        target_id,
                        direction
                    )
                )

            except sqlite3.IntegrityError:
                duplicate_edges += 1

            # Save periodically
            if total_edges % 100000 == 0:
                connection.commit()
                print(
                    f"Checked {total_edges:,} relationships..."
                )

    connection.commit()

    cursor.execute(
        "SELECT COUNT(*) FROM relationships"
    )

    unique_edges = cursor.fetchone()[0]

    connection.close()

    print("\nDUPLICATE RELATIONSHIP RESULTS")
    print("------------------------------")

    print(f"Total relationships: {total_edges:,}")
    print(f"Unique relationships: {unique_edges:,}")
    print(f"Duplicate relationships: {duplicate_edges:,}")

    print("\nDuplicate relationship check completed.")


if __name__ == "__main__":
    main()