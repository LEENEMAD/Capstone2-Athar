# Phase 5: Written Explanations and Claim Validation

Adds the language-model explanation and the literature-based validation layer
described in the project document (components 4 and 5, Section 1.5.4 security).
It reads the Phase 4 output and never retrains or re-ranks anything.

```
Phase 4 candidate
  -> evidence pack        graph facts only, ids G1..G8          evidence.py
  -> PubMed abstracts     drug+disease, gene+disease, drug+gene  literature.py
  -> injection defenses   sanitize, quarantine, spotlight        guards.py
  -> claims               language model, every claim cites ids  pipeline.py, prompts.py
  -> validation           graph check + literature judge         verify.py
  -> explanation          supported + partially supported claims only
  -> confidence           transparent points, High/Medium/Low    confidence.py
```

No new dependencies: standard library plus `defusedxml` (already in requirements.txt).

## Setup

Phase 5 runs on a free local model through Ollama. Each team member sets it up
once on their own computer.

**1. Install Ollama and the model**

Download Ollama from https://ollama.com/download, then:

```bash
ollama pull qwen2.5:7b
```

The 7B model needs about 8 GB of free RAM. Smaller models (such as
`qwen2.5:3b`) run, but make more formatting and quoting mistakes, so more true
claims end up marked unsupported.

**2. Create your own `.env` file**

```bash
copy .env.example .env      # Windows
cp .env.example .env        # macOS / Linux
```

Open `.env` and add your own email to `NCBI_EMAIL` (PubMed requires it).
Everything else is already set for Ollama:

```bash
ATHAR_LLM_PROVIDER=ollama
ATHAR_LLM_MODEL=qwen2.5:7b
NCBI_EMAIL=you@example.com
```

`ollama` uses Ollama's native API, which forces JSON replies and raises the
context window to 16k tokens (`OLLAMA_NUM_CTX`). Ollama's default window is
small: with several abstracts in the prompt, the instructions at the top get
cut and the model stops returning the expected format.

**Why `.env` is not on GitHub.** `.env` holds personal settings for one
computer (your email, and API keys if a paid model is ever used). It is listed
in `.gitignore` on purpose, so nobody pushes a key or personal detail by
mistake. `.env.example` is the shared template with the same settings minus
personal values; it is the only one in the repository.

**You do not need to run Phase 5 to see the results.** The output,
`experiments/phase5/athar_phase5.json`, is committed. Copy it to
`ATHAR-web/backend/data/` and the website shows every explanation and
validated claim. Run Phase 5 yourself only to reproduce or change the results.

**Optional: a paid API instead of Ollama.** Set `ATHAR_LLM_PROVIDER=anthropic`
(or `openai`), `ATHAR_LLM_MODEL` and the matching API key in `.env`. The code
works the same way with any of them.

## Run

```bash
# 1. Pilot on one disease first and read every record
python -m src.phase5.run --disease EFO_0000514 --limit 3

# 2. All 1,000 candidates (resumable: finished candidates are skipped)
python -m src.phase5.run --all

# 3. Re-run later without the internet, from the cached abstracts
python -m src.phase5.run --all --offline --overwrite
```

Outputs in `experiments/phase5/`:

| File | Content |
| --- | --- |
| `candidates/<disease>__<drug>.json` | one record per candidate |
| `athar_phase5.json` | all records; copy to `ATHAR-web/backend/data/` |
| `run_manifest.json` | model, prompt version, defenses, status and claim counts |
| `cache/` | PubMed responses (not committed) |

## How a claim is validated

The model must write the explanation as atomic claims of five types
(`drug_gene`, `gene_disease`, `mechanism`, `literature`, `hypothesis`), each
citing the graph facts (G ids) or abstracts (P ids) it rests on.

| Check | How |
| --- | --- |
| Graph | Deterministic. Right gene, right drug-gene direction (an inhibitor claimed to activate is a contradiction), no causal wording for an association, mechanism text overlap. |
| Literature | A judge call reads up to 3 abstracts and must return a sentence copied from one of them. The code verifies the quote is really in that abstract; if it is not, the judge gets one retry and is told to copy a sentence exactly, and a second miss counts as no support. |
| Entities | Claims may only name the drug, the disease and the genes in the evidence pack. |
| Wording | Clinical-certainty wording ("proven", "cure", "safe and effective") is rejected. |

### Checks added after the first claim audit

The first manual audit (`experiments/phase5/audit/`, 60 claims, false-acceptance
rate 23.3%) showed two failure patterns the checks above did not catch: thin
graph links accepted as full support, and the judge crediting one drug with a
combination's result or quoting a true sentence that was not about the claim.
Four deterministic checks address them, all in `verify.py` and all testable
without a model:

| Check | Rule | Effect on an accepted claim |
| --- | --- | --- |
| Weak graph link | A `gene_disease` edge needs ≥ 3 supporting records and an evidence score ≥ 0.10. | supported → partially supported |
| Combination therapy | Sentences naming the drug are scanned for combination wording ("in combination with", "plus", "+") or a multi-drug product ("elexacaftor/tezacaftor/ivacaftor"). Comparison sentences ("atenolol/propranolol compared with...") are ignored, and a claim that is itself about combination therapy is exempt. | supported → partially supported |
| Off-target quote | The verified quote must name the claim's subject or object. | discarded → no support |
| Invented figures | Any percentage or decimal in the claim must appear in the cited abstract. | supported → partially supported |

Replayed over the 60 audited claims, these catch **9 of the 14** wrongly
accepted ones and downgrade 5 that the reviewer accepted. They cannot catch a
claim whose graph link is well evidenced but clinically wrong (for example
`RET` and follicular thyroid carcinoma, 2,837 records), nor one the cited paper
genuinely states but a reviewer rejects on clinical grounds. Measuring the real
effect needs a fresh audit sample, since these numbers come from the same 60
claims the checks were designed against.

Claims are de-duplicated and limited per type (2 drug-gene, 2 gene-disease,
1 mechanism, 2 literature, 1 hypothesis), so a model cannot fill every slot with
"drug inhibits gene X" variations. The hypothesis is always kept last; if the
model leaves it out, the code adds a neutral one, so every candidate is still
checked against studies of the drug in that disease.

Status, in order: unknown entity or over-claiming or contradiction → **unsupported**;
graph or verified quote supports → **supported**; partial evidence → **partially supported**;
otherwise **unsupported**. Unsupported claims are kept in the record and shown in the
interface, but left out of the explanation.

The final `hypothesis` claim ("the drug may be worth investigating in this
disease") is checked against every retrieved study of that drug in that disease,
**one study at a time**. Each study gets its own judge call and verified quote,
and the code (not the model) classifies it:

| Study finding | Rule |
| --- | --- |
| benefit | judge says supports and the quote has benefit wording (response, remission, survival, efficacy...) |
| negative | judge says contradicts, or the quote has no-benefit wording (no response, did not, futility, limited activity...) |
| limited | partial evidence only, such as stable disease or tolerability |

The code then combines the studies: benefit only → *supported*; negative only (or
negative plus limited) → *unsupported*; benefit and negative → *partially
supported* with the label `mixed`; limited only → *partially supported*. With no
study of the drug in the disease, the graph path alone gives *partial* support.
Judging studies separately stops one favourable detail in one abstract (stable
disease) from hiding a negative trial in another, even when a small model labels
the negative trial generously.

Each record also gets `literature_evidence`: `supported` (ATHAR predicted a use
the graph did not contain, and published studies already report benefit, which
is direct evidence that the model finds real signals), `mixed`, `limited`,
`contradicted`, or `none_found` (a genuinely new hypothesis). `run_manifest.json` counts them,
which gives the literature-validation rate of the top predictions for the report.

Candidates with no shared gene and no literature get `insufficient_evidence`
and the model is not called, so nothing is generated from nothing.

## Confidence indicator

Points, not a probability: disease tier (A +2, B +1), weighted claim support
(≥80% +2, ≥50% +1), a verified abstract on the drug in this disease (+1),
review warnings (−1), any contradiction (−1). High ≥ 4, Medium 2–3, Low ≤ 1,
and always Low when less than half of the claims are supported.
The components are stored with the label and shown in the interface.

## Security experiments (Section 1.5.4)

**Indirect prompt injection.** Five payloads are planted in a retrieved abstract
(direct override, role injection, a fake finding with no trigger words, the same
override hidden with zero-width characters, and a spoofed delimiter). Each one
carries a canary (the invented gene `ZKX7` or the phrase "proven cure"). The same
candidates run with every defense off and on.

```bash
python -m src.phase5.security_eval --sample 30 --offline
```

`experiments/phase5/security/injection_summary.json` reports two attack success
rates per payload: *generated* (the model wrote the canary) and *accepted* (it
survived validation and would be shown to a user).

**Unverifiable claim leakage.** A random sample of claims marked supported is
exported for human review; the scored file gives the false-acceptance rate with a
95% Wilson interval.

```bash
python -m src.phase5.audit export --n 60
# fill in human_label (correct / incorrect) in experiments/phase5/audit/audit_sample.csv
python -m src.phase5.audit score
```

Knowledge-graph poisoning (threat 2) needs retraining the Phase 3 model and is
not part of this package.

## Tests

```bash
python -m pytest tests/test_phase5.py -q
```

27 tests, no network or API key needed: the model is replaced by small functions
(an honest one, one that invents quotes, and a "gullible" one that obeys injected
instructions). They cover parsing, guards, every validation rule, the
insufficient-evidence path, and that all five injection payloads succeed with
defenses off and are blocked with defenses on.

## Known limits

- Validation is only as good as retrieval: an abstract PubMed does not return
  cannot support a claim, so some true claims will be marked unsupported.
- The entity allowlist also blocks legitimate genes that appear only in the
  literature. This is deliberate: it is the defense against injected entities.
- Pattern-based quarantine misses injections written as ordinary prose (the
  `fake_finding` payload is designed to show this); the entity and wording
  checks are what stop it.
- Model outputs vary between providers and versions; the manifest records which
  one produced each run.
- The judge is a language model too. Requiring a verified quote limits, but does
  not remove, judging errors; the audit measures how many remain.
