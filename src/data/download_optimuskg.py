from pathlib import Path
import optimuskg


# Pin the dataset version so every team member uses
# exactly the same OptimusKG snapshot.
OPTIMUSKG_DOI = "doi:10.7910/DVN/IYNGEV"


def main():

    project_root = Path(__file__).resolve().parents[2]

    data_dir = (
        project_root
        / "data"
        / "raw"
        / "optimuskg"
    )

    data_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    print("ATHAR - OptimusKG Download")
    print("--------------------------")

    # Make downloads stay inside the ATHAR project
    optimuskg.set_cache_dir(data_dir)

    # Freeze the dataset version
    optimuskg.set_doi(OPTIMUSKG_DOI)

    print("\nDataset DOI:")
    print(OPTIMUSKG_DOI)

    # Core node files needed for ATHAR
    files = [
        "nodes/drug.parquet",
        "nodes/disease.parquet",
        "nodes/gene.parquet",
        "nodes/pathway.parquet",

        # Core relationships
        "edges/drug_disease.parquet",
        "edges/drug_gene.parquet",
        "edges/disease_gene.parquet",
        "edges/pathway_gene.parquet",
    ]

    print("\nDownloading ATHAR core graph files...\n")

    for file_name in files:

        print(f"Downloading: {file_name}")

        local_path = optimuskg.get_file(
            file_name
        )

        print(f"Saved: {local_path}\n")

    print("Core OptimusKG download completed.")


if __name__ == "__main__":
    main()