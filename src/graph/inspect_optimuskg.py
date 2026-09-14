from pathlib import Path
import polars as pl


def inspect_file(file_path):

    print("\n" + "=" * 70)
    print(f"FILE: {file_path.name}")
    print("=" * 70)

    # File size
    size_mb = file_path.stat().st_size / (1024 * 1024)

    print(f"\nFile size: {size_mb:.2f} MB")

    # Lazy reader - does not load the whole file
    df = pl.scan_parquet(file_path)

    # Schema
    schema = df.collect_schema()

    print("\nCOLUMNS")
    print("-------")

    for column_name, data_type in schema.items():
        print(f"{column_name}: {data_type}")

    # Row count
    row_count = (
        df.select(pl.len())
        .collect()
        .item()
    )

    print(f"\nRows: {row_count:,}")

    # First 3 records only
    print("\nFIRST 3 ROWS")
    print("------------")

    preview = (
        df
        .head(3)
        .collect()
    )

    print(preview)


def main():

    project_root = Path(__file__).resolve().parents[2]

    optimuskg_dir = (
        project_root
        / "data"
        / "raw"
        / "optimuskg"
    )

    node_dir = optimuskg_dir / "nodes"
    edge_dir = optimuskg_dir / "edges"

    print("ATHAR - OptimusKG Inspection")
    print("----------------------------")

    files = [

        # Nodes
        node_dir / "drug.parquet",
        node_dir / "disease.parquet",
        node_dir / "gene.parquet",
        node_dir / "pathway.parquet",

        # Edges
        edge_dir / "drug_disease.parquet",
        edge_dir / "drug_gene.parquet",
        edge_dir / "disease_gene.parquet",
        edge_dir / "pathway_gene.parquet",
    ]

    for file_path in files:

        if not file_path.exists():

            print(f"\nERROR: File not found:")
            print(file_path)

            continue

        inspect_file(file_path)

    print("\n" + "=" * 70)
    print("OptimusKG inspection completed.")
    print("=" * 70)


if __name__ == "__main__":
    main()