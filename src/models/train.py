"""
ATHAR Phase 3 - train one link-prediction model on one graph variant.

Model selection uses the VALIDATION split only. This script never
touches the test queries; see final_test.py for that.

Examples (run from the repository root):

    python -m src.models.train --model distmult --variant score_005
    python -m src.models.train --model complex  --variant full --dim 256
    python -m src.models.train --model rgcn     --variant score_005 --steps-per-epoch 500
"""

import argparse
import copy
import time

import polars as pl
import torch
from torch.nn import functional as F

from src.models.common import (
    MODEL_NAMES,
    build_model,
    default_run_name,
    evaluate_scores,
    full_message_graph,
    new_run_dir,
    pick_device,
    score_queries,
    set_seed,
    write_json,
)
from src.models.graph_data import (
    DEFAULT_EXPERIMENT_DIR,
    DEFAULT_PROCESSED_DIR,
    GRAPH_VARIANTS,
    load_evaluation,
    load_graph,
)
from src.models.rgcn import build_message_graph


def parse_args(argv=None):

    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])

    parser.add_argument("--model", required=True, choices=MODEL_NAMES)
    parser.add_argument("--variant", default="score_005", choices=GRAPH_VARIANTS)

    parser.add_argument("--dim", type=int, default=200)
    parser.add_argument("--epochs", type=int, default=50)
    parser.add_argument("--batch-size", type=int, default=4096)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--negatives", type=int, default=32,
                        help="Type-constrained negatives per positive triple.")
    parser.add_argument("--adversarial-temperature", type=float, default=1.0,
                        help="Self-adversarial negative weighting; 0 disables it.")
    parser.add_argument("--reg-weight", type=float, default=0.0)
    parser.add_argument("--margin", type=float, default=12.0,
                        help="TransE only.")
    parser.add_argument("--target-oversample", type=int, default=10,
                        help="How many times each training INDICATION triple "
                             "appears per epoch. It is <1%% of all triples, so "
                             "without oversampling the model barely sees it.")
    parser.add_argument("--steps-per-epoch", type=int, default=None,
                        help="Cap optimiser steps per epoch (useful for R-GCN).")
    parser.add_argument("--target-loss", choices=["sampled", "1toN"], default="sampled",
                        help="1toN adds a cross-entropy loss that ranks every "
                             "candidate drug for each training INDICATION, "
                             "matching how the model is evaluated.")
    parser.add_argument("--target-loss-weight", type=float, default=1.0,
                        help="Weight of the 1toN loss next to the sampled loss.")

    parser.add_argument("--rgcn-layers", type=int, default=2)
    parser.add_argument("--rgcn-bases", type=int, default=4)
    parser.add_argument("--rgcn-dropout", type=float, default=0.2)
    parser.add_argument("--rgcn-graph-edges", type=int, default=50_000,
                        help="Triples sampled as the message graph per step.")

    parser.add_argument("--eval-every", type=int, default=5)
    parser.add_argument("--patience", type=int, default=3,
                        help="Evaluations without validation-MRR improvement "
                             "before early stopping.")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--run-name", default=None)
    parser.add_argument("--processed-dir", default=str(DEFAULT_PROCESSED_DIR))
    parser.add_argument("--experiment-dir", default=str(DEFAULT_EXPERIMENT_DIR))

    return parser.parse_args(argv)


def sample_negatives(positives, count, entity_type_index, type_start, type_count):
    """
    Corrupt the head or tail of each positive with a random entity of the
    SAME type (e.g. a drug is only replaced by another drug).

    positives: (B, 3) -> returns heads, tails of shape (B, count)
    """

    batch = positives.shape[0]
    device = positives.device

    head = positives[:, 0:1].expand(batch, count)
    tail = positives[:, 2:3].expand(batch, count)

    corrupt_head = torch.rand(batch, count, device=device) < 0.5
    replaced = torch.where(corrupt_head, head, tail)

    entity_type = entity_type_index[replaced]
    random_entity = type_start[entity_type] + (
        torch.rand(batch, count, device=device) * type_count[entity_type]
    ).long()

    negative_head = torch.where(corrupt_head, random_entity, head)
    negative_tail = torch.where(corrupt_head, tail, random_entity)

    return negative_head, negative_tail


def loss_function(positive_scores, negative_scores, temperature):

    positive_loss = F.softplus(-positive_scores)

    if temperature > 0:
        weights = torch.softmax(negative_scores * temperature, dim=1).detach()
    else:
        weights = torch.full_like(negative_scores, 1.0 / negative_scores.shape[1])

    negative_loss = (weights * F.softplus(negative_scores)).sum(dim=1)

    return ((positive_loss + negative_loss) / 2).mean()


def build_target_tensors(graph, candidate_index, device):
    """
    Lookups for the 1toN loss, from TRAINING indications only:
    candidate position of each entity (-1 if not a candidate), and for each
    disease the candidate drugs it is already known to be treated by.
    """

    candidate_position = torch.full((graph.num_entities,), -1, dtype=torch.long)
    candidate_position[candidate_index] = torch.arange(candidate_index.numel())

    target = graph.triples[graph.triples[:, 1] == graph.target_relation_index]
    diseases = target[:, 2].unique()

    disease_row = torch.full((graph.num_entities,), -1, dtype=torch.long)
    disease_row[diseases] = torch.arange(diseases.numel())

    known = torch.zeros(diseases.numel(), candidate_index.numel(), dtype=torch.bool)
    drug_position = candidate_position[target[:, 0]]
    keep = drug_position >= 0
    known[disease_row[target[keep, 2]], drug_position[keep]] = True

    return candidate_position.to(device), disease_row.to(device), known.to(device)


def one_to_n_loss(model, entities, relation_vector, positives, candidates, lookups):
    """Cross-entropy of the true drug against every other candidate drug."""

    candidate_position, disease_row, known = lookups

    position = candidate_position[positives[:, 0]]
    valid = position >= 0

    if not valid.any():
        return None

    position = position[valid]
    diseases = positives[valid, 2]

    logits = model.score_heads(entities, relation_vector, diseases, candidates)

    # Other drugs known to treat this disease are not wrong answers.
    mask = known[disease_row[diseases]].clone()
    mask[torch.arange(position.numel(), device=mask.device), position] = False
    logits = logits.masked_fill(mask, float("-inf"))

    return F.cross_entropy(logits, position)


def main(argv=None):

    args = parse_args(argv)
    config = vars(args).copy()

    set_seed(args.seed)
    device = pick_device(args.device)

    print("ATHAR - Phase 3 Model Training")
    print("------------------------------")
    print(f"Model:   {args.model}")
    print(f"Variant: {args.variant}")
    print(f"Device:  {device}")

    graph = load_graph(args.variant, args.processed_dir)
    validation = load_evaluation(graph, "validation", args.processed_dir)

    run_name = args.run_name or default_run_name(args.model, args.variant, args.seed)
    run_dir = new_run_dir(args.experiment_dir, run_name)
    config["run_name"] = run_name
    config["device"] = str(device)
    write_json(run_dir / "config.json", config)

    print(f"\nRun folder: {run_dir}")

    # =================================================
    # Model and tensors
    # =================================================

    model = build_model(config, graph).to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=args.lr)

    num_parameters = sum(p.numel() for p in model.parameters())
    print(f"Parameters: {num_parameters:,}")

    triples = graph.triples.to(device)
    entity_type_index = graph.entity_type_index.to(device)
    type_start = graph.type_start.to(device)
    type_count = graph.type_count.to(device)

    # Each epoch = every triple once + extra copies of the INDICATION triples.
    epoch_triple_ids = torch.cat(
        [torch.arange(graph.triples.shape[0])]
        + [graph.target_triple_ids()] * max(args.target_oversample - 1, 0)
    )

    print(f"Positive triples per epoch: {epoch_triple_ids.numel():,}")

    target_lookups = None
    candidates = validation.candidate_index.to(device)

    if args.target_loss == "1toN":
        target_lookups = build_target_tensors(graph, validation.candidate_index, device)
        print(f"Target loss: 1toN over {candidates.numel():,} candidate drugs "
              f"(weight {args.target_loss_weight})")

    inference_graph = None
    in_batch = None

    if model.uses_message_graph:
        inference_graph = full_message_graph(model, graph, device)
        in_batch = torch.zeros(graph.triples.shape[0], dtype=torch.bool)

    # =================================================
    # Training loop with validation early stopping
    # =================================================

    history = []
    best = {"MRR": -1.0, "epoch": 0}
    best_state = None
    evaluations_without_improvement = 0
    start_time = time.time()

    for epoch in range(1, args.epochs + 1):

        model.train()
        epoch_start = time.time()

        order = epoch_triple_ids[torch.randperm(epoch_triple_ids.numel())]
        batches = order.split(args.batch_size)

        if args.steps_per_epoch:
            batches = batches[:args.steps_per_epoch]

        total_loss = 0.0

        for batch_ids in batches:

            message_graph = None

            if model.uses_message_graph:
                message_graph = sample_message_graph(
                    graph, batch_ids, args.rgcn_graph_edges, in_batch
                ).to(device)

            positives = triples[batch_ids.to(device)]

            negative_head, negative_tail = sample_negatives(
                positives, args.negatives,
                entity_type_index, type_start, type_count,
            )

            entities = model.entity_representations(message_graph)
            relations = model.relation_representations()

            h = entities[positives[:, 0]]
            r = relations[positives[:, 1]]
            t = entities[positives[:, 2]]

            positive_scores = model.score_embeddings(h, r, t)
            negative_scores = model.score_embeddings(
                entities[negative_head], r.unsqueeze(1), entities[negative_tail]
            )

            loss = loss_function(
                positive_scores, negative_scores, args.adversarial_temperature
            )

            if target_lookups is not None:
                is_target = positives[:, 1] == graph.target_relation_index
                if is_target.any():
                    target_loss = one_to_n_loss(
                        model, entities, relations[graph.target_relation_index],
                        positives[is_target], candidates, target_lookups,
                    )
                    if target_loss is not None:
                        loss = loss + args.target_loss_weight * target_loss

            if args.reg_weight > 0:
                loss = loss + args.reg_weight * model.regularization(h, r, t)

            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            optimizer.step()
            model.post_step()

            total_loss += loss.item()

        row = {
            "epoch": epoch,
            "loss": total_loss / len(batches),
            "epoch_seconds": time.time() - epoch_start,
        }

        print(
            f"Epoch {epoch:>3} | loss {row['loss']:.4f} "
            f"| {row['epoch_seconds']:.1f}s"
        )

        # ---------------------------------------------
        # Validation
        # ---------------------------------------------

        if epoch % args.eval_every == 0 or epoch == args.epochs:

            scores = score_queries(model, graph, validation, device, inference_graph)
            metrics, _ = evaluate_scores(scores, validation)

            row.update({f"val_{k}": v for k, v in metrics.items() if k != "queries"})

            print(
                f"          validation MRR {metrics['MRR']:.4f} "
                f"| Hits@1 {metrics['Hits@1']:.4f} "
                f"| Hits@10 {metrics['Hits@10']:.4f} "
                f"| median rank {metrics['MedianRank']:.1f}"
            )

            if metrics["MRR"] > best["MRR"]:
                best = {"MRR": metrics["MRR"], "epoch": epoch}
                best_state = copy.deepcopy(
                    {k: v.detach().cpu() for k, v in model.state_dict().items()}
                )
                torch.save(
                    {"state_dict": best_state, "num_entities": graph.num_entities},
                    run_dir / "model.pt",
                )
                evaluations_without_improvement = 0
            else:
                evaluations_without_improvement += 1

            if evaluations_without_improvement >= args.patience:
                history.append(row)
                print(f"\nEarly stopping: no improvement for {args.patience} evaluations.")
                break

        history.append(row)

    training_seconds = time.time() - start_time

    # =================================================
    # Final validation with the best checkpoint
    # =================================================

    model.load_state_dict(best_state)
    scores = score_queries(model, graph, validation, device, inference_graph)
    metrics, results = evaluate_scores(scores, validation)

    pl.DataFrame(history).write_csv(run_dir / "history.csv")
    results.write_parquet(run_dir / "validation_ranks.parquet")

    write_json(
        run_dir / "metrics.json",
        {
            "run_name": run_name,
            "model": args.model,
            "variant": args.variant,
            "seed": args.seed,
            "split": "validation",
            "best_epoch": best["epoch"],
            "epochs_run": history[-1]["epoch"],
            "training_seconds": training_seconds,
            "parameters": num_parameters,
            "validation": metrics,
        },
    )

    print("\nBEST VALIDATION RESULT")
    print("----------------------")
    print(f"Best epoch: {best['epoch']}")

    for name, value in metrics.items():
        print(f"{name}: {value:.4f}" if isinstance(value, float) else f"{name}: {value}")

    print(f"\nTraining time: {training_seconds / 60:.1f} min")
    print(f"Saved to: {run_dir}")

    return run_dir


def sample_message_graph(graph, batch_ids, num_edges, in_batch):
    """
    Random subgraph for one R-GCN step. The triples being scored in this
    batch are removed so the model cannot copy the answer from its input.
    """

    sampled = torch.randint(graph.triples.shape[0], (num_edges,))

    in_batch[batch_ids] = True
    sampled = sampled[~in_batch[sampled]]
    in_batch[batch_ids] = False

    return build_message_graph(graph.triples[sampled], graph.num_relations)


if __name__ == "__main__":
    main()
