from enum import Enum

from pydantic import BaseModel, Field


class ValidationStatus(str, Enum):
    supported = "supported"
    partially_supported = "partially_supported"
    unsupported = "unsupported"


class Disease(BaseModel):
    id: str
    name: str
    confidence_tier: str
    tier_meaning: str
    validation_mrr: float
    validation_queries: int
    median_rank: float
    disease_genes: int
    candidate_count: int


class PredictionRequest(BaseModel):
    disease_id: str = Field(pattern=r"^(EFO|MONDO)_\d{7}$")
    # Phase 4 explains the top 10 candidates per disease.
    limit: int = Field(default=10, ge=1, le=10)


class CandidateWarning(BaseModel):
    code: str
    message: str


class CandidateSummary(BaseModel):
    id: str
    drug_id: str
    drug_name: str
    rank: int
    rank_all: int
    # Raw final-blend score: can be negative, only comparable inside one disease list.
    model_score: float
    relative_score: float = Field(ge=0, le=1)
    confidence_tier: str
    training_indications: int
    shared_gene_paths: int
    warnings: list[CandidateWarning]
    confidence_level: str | None = None
    literature_evidence: str | None = None


class PredictionResponse(BaseModel):
    request_id: str
    disease: Disease
    model_version: str
    candidates: list[CandidateSummary]
    research_warning: str


class GeneEvidence(BaseModel):
    gene_id: str
    gene_symbol: str
    gene_name: str
    drug_gene_relation: str
    disease_gene_relation: str
    disease_gene_evidence_score: float | None
    disease_gene_evidence_count: int | None
    mechanisms_of_action: list[str]
    mechanism_truncated: bool
    drug_sources: list[str]
    disease_sources: list[str]
    relation_conflict: bool


# Phase 5: claim validation and literature.
class Claim(BaseModel):
    id: str
    text: str
    type: str
    status: ValidationStatus
    evidence_ids: list[str]
    reason: str
    quote: str | None = None
    quote_pmid: str | None = None


class LiteratureEvidence(BaseModel):
    id: str
    pmid: str
    title: str
    source: str
    year: int | None = None
    url: str


class Confidence(BaseModel):
    level: str
    points: int
    support_ratio: float
    components: dict[str, int]


class CandidateDetail(CandidateSummary):
    disease: Disease
    evidence: list[GeneEvidence]
    limitation: str
    research_warning: str
    explanation: str | None = None
    claims: list[Claim] = []
    literature: list[LiteratureEvidence] = []
    confidence: Confidence | None = None
    phase5_status: str | None = None
    phase5_notes: list[str] = []
    generated_by: str | None = None
