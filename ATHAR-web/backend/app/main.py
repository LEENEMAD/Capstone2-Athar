from uuid import uuid4

from fastapi import FastAPI, HTTPException, Path, Query
from fastapi.middleware.cors import CORSMiddleware

from .athar_repository import MODEL_VERSION, RESEARCH_WARNING, get_repository
from .schemas import CandidateDetail, Disease, PredictionRequest, PredictionResponse


app = FastAPI(
    title="ATHAR Research API",
    version="0.2.0",
    description="Serves ATHAR's locked final-blend rankings and Phase 4 gene-level explanations.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.get("/api/health")
def health() -> dict[str, str]:
    repo = get_repository()
    return {"status": "ok", "service": "athar-api", "diseases": str(len(repo.list_diseases()))}


@app.get("/api/diseases", response_model=list[Disease])
def diseases(search: str = Query(default="", max_length=100)):
    return get_repository().list_diseases(search)


@app.post("/api/predictions", response_model=PredictionResponse)
def create_prediction(request: PredictionRequest):
    repo = get_repository()
    disease = repo.get_disease(request.disease_id)
    if not disease:
        raise HTTPException(status_code=404, detail="This disease is not in ATHAR's 100 explained diseases.")
    return {
        "request_id": str(uuid4()),
        "disease": disease,
        "model_version": MODEL_VERSION,
        "candidates": repo.ranked_candidates(request.disease_id, request.limit),
        "research_warning": RESEARCH_WARNING,
    }


@app.get("/api/candidates/{candidate_id}", response_model=CandidateDetail)
def get_candidate(candidate_id: str = Path(max_length=60)):
    detail = get_repository().candidate_detail(candidate_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Candidate not found.")
    return detail
