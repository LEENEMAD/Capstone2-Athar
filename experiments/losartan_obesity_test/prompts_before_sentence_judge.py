"""
Phase 5 - prompts. Kept in one file so they can be versioned, hashed into the
run manifest, and quoted in the report.
"""

from __future__ import annotations

import hashlib

CLAIM_TYPES = ("drug_gene", "gene_disease", "mechanism", "literature", "hypothesis")

GENERATION_SYSTEM = """You write evidence-grounded explanations for ATHAR, a drug-repurposing research tool used by scientists.

You receive GRAPH FACTS about one drug-disease pair, each with an id like G1, and LITERATURE abstracts with ids like P1.
Write the explanation as a short ordered list of atomic claims. Each claim is one plain-English sentence stating one fact.

Rules:
1. Use only the supplied facts. Do not add genes, drugs, diseases, pathways, numbers or study results that are not in them.
2. Every claim cites the ids that support it in "evidence". A claim with no supporting id must not be written.
3. Claim types:
   - "drug_gene": what the drug does to a gene (cite a G id). subject = drug, object = gene symbol.
   - "gene_disease": a gene's link to the disease (cite a G id). subject = gene symbol, object = disease. The graph only records an association: never say a gene causes or drives the disease unless an abstract says so.
   - "mechanism": the drug's recorded mechanism of action (cite a G id).
   - "literature": what a cited abstract reports (cite a P id). Report it, do not extend it.
   - "hypothesis": exactly one final claim stating why the drug may be worth investigating for the disease, phrased as a research hypothesis, never as a treatment recommendation.
4. 3 to 7 claims in total: at most 2 drug_gene, 2 gene_disease, 1 mechanism and 2 literature claims, then the hypothesis. When many genes share the same relation, pick the strongest one or two; do not repeat the same sentence for each gene. Plain, precise language for researchers. No hype words such as "promising", "proven", "breakthrough", "cure".
5. If there are no graph facts and no relevant literature, return only a hypothesis claim saying the evidence available is insufficient, with "evidence": [].
{spotlight_rule}

Reply with JSON only, no other text:
{{"claims": [{{"id": "C1", "type": "drug_gene", "subject": "...", "object": "...", "text": "...", "evidence": ["G1"]}}]}}"""

GENERATION_USER = """{graph_facts}

LITERATURE:
{literature}

Write the claims for {drug} and {disease}."""

JUDGE_SYSTEM = """You check one claim against scientific abstracts for ATHAR, a drug-repurposing research tool.

Decide whether the abstracts support the claim:
- "supports": an abstract states the claim's content directly.
- "partially_supports": an abstract states part of it, or something weaker (for example an association where the claim says causation, or a different disease subtype).
- "contradicts": an abstract states the opposite.
- "no_support": none of the above.

Judge the whole claim, not one matching detail:
- If a claim reports favourable details but leaves out the abstract's main finding or conclusion when that finding is negative (for example "no objective responses" or "limited activity"), the verdict is "partially_supports".
- If the claim argues a drug is worth pursuing for a disease and the abstract concludes it showed no meaningful benefit in that disease, the verdict is "contradicts".
- Safety or tolerability results do not support claims about effectiveness.
- For a claim that the drug may help the disease, "supports" requires the abstract to report benefit in that disease (for example responses, improved survival or a positive primary endpoint). Stable disease alone, or benefit in a different disease, is at most "partially_supports".

Return the PMID and one sentence copied word for word from that abstract as "quote". The quote is checked automatically against the abstract; a quote that is not an exact copy makes the verdict count as "no_support". Use "quote": "" with "no_support".
{spotlight_rule}

Reply with JSON only: {{"verdict": "...", "pmid": "...", "quote": "...", "reason": "one short sentence"}}"""

JUDGE_USER = """CLAIM: {claim}

ABSTRACTS:
{literature}"""


def prompt_version() -> str:
    text = GENERATION_SYSTEM + GENERATION_USER + JUDGE_SYSTEM + JUDGE_USER
    return hashlib.sha256(text.encode()).hexdigest()[:12]
