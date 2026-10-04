"""
Shared helpers for Phase 3: device/seed setup, building models from a
config, scoring the frozen queries and writing run folders.
"""

from datetime import datetime
from pathlib import Path
import json
import random

import numpy as np
import torch

from src.evaluation.ranking_metrics import evaluate_score_matrix
from src.models.graph_data import DEFAULT_EXPERIMENT_DIR
from src.models.kge import ComplEx, DistMult, TransE
from src.models.rgcn import RGCN, build_message_graph


MODEL_NAMES = ["transe", "distmult", "complex", "rgcn"]


def pick_device(requested="auto"):

    if requested != "auto":
        return torch.device(requested)

    if torch.cuda.is_available():
        return torch.device("cuda")

    if torch.backends.mps.is_available():
        return torch.device("mps")

    return torch.device("cpu")


def set_seed(seed):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


def build_model(config, graph):

    name = config["model"]
    args = (graph.num_entities, graph.num_relations, config["dim"])

    if name == "transe":
        return TransE(*args, margin=config["margin"])

    if name == "distmult":
        return DistMult(*args)

    if name == "complex":
        return ComplEx(*args)

    if name == "rgcn":
        return RGCN(
            *args,
            num_layers=config["rgcn_layers"],
            num_bases=config["rgcn_bases"],
            dropout=config["rgcn_dropout"],
        )

    raise ValueError(f"Unknown model {name!r}. Expected one of {MODEL_NAMES}.")


def full_message_graph(model, graph, device):
    """Message graph over every training triple (R-GCN inference only)."""

    if not model.uses_message_graph:
        return None

    return build_message_graph(graph.triples, graph.num_relations).to(device)


@torch.no_grad()
def score_queries(model, graph, evaluation, device, message_graph=None, batch_size=256):
    """
    Score (?drug, INDICATION, disease) for every query and candidate drug.

    Returns a numpy array of shape (queries, candidate drugs) in the
    order expected by src/evaluation/ranking_metrics.py.
    """

    model.eval()

    entities = model.entity_representations(message_graph)
    relation_vector = model.relation_representations()[graph.target_relation_index]

    candidates = evaluation.candidate_index.to(device)
    diseases = evaluation.query_disease_index.to(device)

    rows = []

    for start in range(0, diseases.numel(), batch_size):
        rows.append(
            model.score_heads(
                entities,
                relation_vector,
                diseases[start:start + batch_size],
                candidates,
            )
            .float()
            .cpu()
        )

    return torch.cat(rows).numpy()


def evaluate_scores(scores, evaluation):
    return evaluate_score_matrix(
        score_matrix=scores,
        queries=evaluation.queries,
        candidate_drugs=evaluation.candidate_drugs,
        known_indications=evaluation.known_indications,
    )


# =====================================================
# Run folders
# =====================================================

def new_run_dir(experiment_dir, run_name):

    run_dir = Path(experiment_dir) / "runs" / run_name

    if run_dir.exists():
        raise FileExistsError(
            f"{run_dir} already exists. Choose another --run-name."
        )

    run_dir.mkdir(parents=True)
    return run_dir


def default_run_name(model, variant, seed):
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return f"{model}_{variant}_s{seed}_{stamp}"


def resolve_run_dir(run, experiment_dir=DEFAULT_EXPERIMENT_DIR):

    path = Path(run)

    if path.is_dir():
        return path

    path = Path(experiment_dir) / "runs" / run

    if not path.is_dir():
        raise FileNotFoundError(f"Run not found: {run}")

    return path


def write_json(path, data):
    with open(path, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=4)


def read_json(path):
    with open(path, encoding="utf-8") as file:
        return json.load(file)


def load_trained_model(run_dir, graph, device):

    config = read_json(Path(run_dir) / "config.json")

    if config["variant"] != graph.variant:
        raise ValueError(
            f"Run was trained on {config['variant']}, "
            f"but graph {graph.variant} was loaded."
        )

    checkpoint = torch.load(
        Path(run_dir) / "model.pt", map_location=device, weights_only=True
    )

    if checkpoint["num_entities"] != graph.num_entities:
        raise ValueError(
            "Entity vocabulary differs from the one used in training. "
            "Was the model graph rebuilt?"
        )

    model = build_model(config, graph).to(device)
    model.load_state_dict(checkpoint["state_dict"])
    model.eval()

    return model, config
