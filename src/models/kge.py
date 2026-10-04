"""
Knowledge-graph embedding baselines: TransE, DistMult, ComplEx.

Every model exposes the same interface so train.py can treat them
(and the R-GCN in rgcn.py) interchangeably:

    entity_representations(message_graph=None) -> (N, D)
    relation_representations()                 -> (R, D)
    score_embeddings(h, r, t)                  -> broadcast score, higher = better
    score_heads(ent, rel_vec, tail, cand)      -> (Q, C) score matrix
    regularization(h, r, t)                    -> scalar
    post_step()                                -> optional constraint after optimiser step
"""

import torch
from torch import nn


class KGEModel(nn.Module):

    uses_message_graph = False

    def __init__(self, num_entities, num_relations, dim):
        super().__init__()

        self.entity = nn.Embedding(num_entities, dim)
        self.relation = nn.Embedding(num_relations, dim)

        nn.init.xavier_uniform_(self.entity.weight)
        nn.init.xavier_uniform_(self.relation.weight)

    def entity_representations(self, message_graph=None):
        return self.entity.weight

    def relation_representations(self):
        return self.relation.weight

    def regularization(self, h, r, t):
        return (h.pow(2).mean() + r.pow(2).mean() + t.pow(2).mean()) / 3

    def post_step(self):
        pass


class TransE(KGEModel):
    """score = margin - || h + r - t ||_2"""

    def __init__(self, num_entities, num_relations, dim, margin=12.0):
        super().__init__(num_entities, num_relations, dim)
        self.margin = margin

    def score_embeddings(self, h, r, t):
        return self.margin - torch.linalg.vector_norm(h + r - t, dim=-1)

    def score_heads(self, entities, relation_vector, tail_index, candidate_index):
        # || h + r - t || = || h - (t - r) ||
        query = entities[tail_index] - relation_vector
        return self.margin - torch.cdist(query, entities[candidate_index])

    @torch.no_grad()
    def post_step(self):
        # Original TransE constraint: entity embeddings on the unit ball.
        norms = self.entity.weight.norm(dim=1, keepdim=True).clamp(min=1.0)
        self.entity.weight.div_(norms)


class DistMult(KGEModel):
    """score = < h, r, t >"""

    def score_embeddings(self, h, r, t):
        return (h * r * t).sum(dim=-1)

    def score_heads(self, entities, relation_vector, tail_index, candidate_index):
        query = entities[tail_index] * relation_vector
        return query @ entities[candidate_index].T


class ComplEx(KGEModel):
    """
    score = Re(< h, r, conj(t) >)

    dim is the real storage size; the complex rank is dim / 2.
    Unlike DistMult it can model the asymmetric Drug -> Disease direction.
    """

    def __init__(self, num_entities, num_relations, dim):
        if dim % 2:
            raise ValueError("ComplEx needs an even embedding dimension.")
        super().__init__(num_entities, num_relations, dim)

    def score_embeddings(self, h, r, t):
        h_re, h_im = h.chunk(2, dim=-1)
        r_re, r_im = r.chunk(2, dim=-1)
        t_re, t_im = t.chunk(2, dim=-1)

        return (
            h_re * r_re * t_re
            + h_im * r_re * t_im
            + h_re * r_im * t_im
            - h_im * r_im * t_re
        ).sum(dim=-1)

    def score_heads(self, entities, relation_vector, tail_index, candidate_index):
        r_re, r_im = relation_vector.chunk(2, dim=-1)
        t_re, t_im = entities[tail_index].chunk(2, dim=-1)
        c_re, c_im = entities[candidate_index].chunk(2, dim=-1)

        # Collect the terms multiplied by h_re and by h_im.
        query_re = r_re * t_re + r_im * t_im
        query_im = r_re * t_im - r_im * t_re

        return query_re @ c_re.T + query_im @ c_im.T
