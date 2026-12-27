import os
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Path, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import admin, auth
from .athar_repository import MODEL_VERSION, RESEARCH_WARNING, get_repository
from .auth import require_user
from .schemas import CandidateDetail, Disease, PredictionRequest, PredictionResponse

# Interactive API docs are off unless ATHAR_ENABLE_DOCS=1, so the public
# deployment does not hand out a map of every endpoint.
DOCS_ENABLED = os.environ.get("ATHAR_ENABLE_DOCS") == "1"

app = FastAPI(
    title="ATHAR Research API",
    version="0.3.0",
    description="Serves ATHAR's locked final-blend rankings and Phase 4 gene-level explanations.",
    docs_url="/docs" if DOCS_ENABLED else None,
    redoc_url="/redoc" if DOCS_ENABLED else None,
    openapi_url="/openapi.json" if DOCS_ENABLED else None,
)
ALLOWED_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,  # needed so the browser sends the session cookie
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Content-Type"],
)


@app.middleware("http")
async def reject_foreign_origins(request, call_next):
    # Defence against cross-site request forgery on top of SameSite=Strict:
    # a request that changes something must come from the ATHAR frontend.
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        if origin is not None and origin not in ALLOWED_ORIGINS:
            return JSONResponse({"detail": "Request origin not allowed."}, status_code=403)
    return await call_next(request)


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    return response


app.include_router(auth.router)
app.include_router(admin.router)


@app.get("/api/health")
def health() -> dict[str, str]:
    repo = get_repository()
    return {"status": "ok", "service": "athar-api", "diseases": str(len(repo.list_diseases()))}


@app.get("/api/diseases", response_model=list[Disease], dependencies=[Depends(require_user)])
def diseases(search: str = Query(default="", max_length=100)):
    return get_repository().list_diseases(search)


@app.post("/api/predictions", response_model=PredictionResponse, dependencies=[Depends(require_user)])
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


@app.get("/api/candidates/{candidate_id}", response_model=CandidateDetail, dependencies=[Depends(require_user)])
def get_candidate(candidate_id: str = Path(max_length=60)):
    detail = get_repository().candidate_detail(candidate_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Candidate not found.")
    return detail
