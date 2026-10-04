"""
Relational Graph Convolutional Network (Schlichtkrull et al., 2018)
with a DistMult decoder, written in plain PyTorch so it runs on
CPU, CUDA and Apple MPS without extra scatter libraries.

Encoder
    x_i' = W_0 x_i + sum_r sum_{j in N_r(i)} (1 / c_{i,r}) W_r x_j
    W_r  = sum_b a_{r,b} V_b      (basis decomposition)

Every relation gets an inverse relation so messages flow both ways.
"""

from dataclasses import dataclass

import torch
from torch import nn
from torch.nn import functional as F


@dataclass
class MessageGraph:
    source: torch.Tensor
    relation: torch.Tensor
    target: torch.Tensor
    norm: torch.Tensor

    def to(self, device):
        return MessageGraph(
            self.source.to(device),
            self.relation.to(device),
            self.target.to(device),
            self.norm.to(device),
        )


def build_message_graph(triples, num_relations):
    """
    Build a bidirectional message graph from (E, 3) CPU triples.

    Edge r: head -> tail. Inverse edge r + R: tail -> head.
    norm = 1 / number of incoming edges of that relation at the target node.
    """

    head, relation, tail = triples[:, 0], triples[:, 1], triples[:, 2]

    source = torch.cat([head, tail])
    target = torch.cat([tail, head])
    relation = torch.cat([relation, relation + num_relations])

    key = target * (2 * num_relations) + relation
    _, inverse, counts = torch.unique(
        key, return_inverse=True, return_counts=True
    )
    norm = 1.0 / counts[inverse].float()

    return MessageGraph(source, relation, target, norm)


class RGCNLayer(nn.Module):

    def __init__(self, in_dim, out_dim, num_message_relations, num_bases):
        super().__init__()

        self.bases = nn.Parameter(torch.empty(num_bases, in_dim, out_dim))
        self.coefficients = nn.Parameter(
            torch.empty(num_message_relations, num_bases)
        )
        self.self_loop = nn.Linear(in_dim, out_dim)

        nn.init.xavier_uniform_(self.bases)
        nn.init.xavier_uniform_(self.coefficients)

    def forward(self, x, graph, edge_chunk_size=None):

        out = self.self_loop(x)

        # Project every node once per basis: (N, B, out)
        x_bases = torch.einsum("ni,bio->nbo", x, self.bases)

        num_edges = graph.source.numel()
        chunk = edge_chunk_size or num_edges

        for start in range(0, num_edges, chunk):
            end = min(start + chunk, num_edges)

            source = graph.source[start:end]
            relation = graph.relation[start:end]

            messages = (
                x_bases[source]
                * self.coefficients[relation].unsqueeze(-1)
            ).sum(dim=1)

            messages = messages * graph.norm[start:end].unsqueeze(-1)

            out = out.index_add(0, graph.target[start:end], messages)

        return out


class RGCN(nn.Module):

    uses_message_graph = True

    def __init__(
        self,
        num_entities,
        num_relations,
        dim,
        num_layers=2,
        num_bases=4,
        dropout=0.2,
        edge_chunk_size=200_000,
    ):
        super().__init__()

        self.entity = nn.Embedding(num_entities, dim)
        self.relation = nn.Embedding(num_relations, dim)

        nn.init.xavier_uniform_(self.entity.weight)
        nn.init.xavier_uniform_(self.relation.weight)

        self.layers = nn.ModuleList(
            RGCNLayer(dim, dim, 2 * num_relations, num_bases)
            for _ in range(num_layers)
        )

        self.dropout = dropout
        self.edge_chunk_size = edge_chunk_size

    def entity_representations(self, message_graph=None):

        if message_graph is None:
            raise ValueError("R-GCN needs a message graph to encode entities.")

        x = self.entity.weight

        for index, layer in enumerate(self.layers):

            # Chunking only matters for no-grad inference on the full graph.
            chunk = None if torch.is_grad_enabled() else self.edge_chunk_size
            x = layer(x, message_graph, edge_chunk_size=chunk)

            if index < len(self.layers) - 1:
                x = F.relu(x)
                x = F.dropout(x, p=self.dropout, training=self.training)

        return x

    def relation_representations(self):
        return self.relation.weight

    # DistMult decoder
    def score_embeddings(self, h, r, t):
        return (h * r * t).sum(dim=-1)

    def score_heads(self, entities, relation_vector, tail_index, candidate_index):
        query = entities[tail_index] * relation_vector
        return query @ entities[candidate_index].T

    def regularization(self, h, r, t):
        return (
            self.entity.weight.pow(2).mean()
            + self.relation.weight.pow(2).mean()
        ) / 2

    def post_step(self):
        pass
