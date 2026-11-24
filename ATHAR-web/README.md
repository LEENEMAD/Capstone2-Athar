# ATHAR Web (أثر) — v0.2

React + FastAPI interface for ATHAR (أثر). Version 0.2.0 replaces the mock data
with the team's real outputs:

| Source | File |
| --- | --- |
| Phase 3 (locked final blend) | `experiments/blends/rankings/selected_diseases.csv` |
| Phase 4 (explanations) | `experiments/explanations/athar_explanations.json` |
| Phase 5 (optional) | `experiments/phase5/athar_phase5.json` |

Copies of both live in `backend/data/`. The backend only **reads** them; it never
runs or retrains the model.

## A standalone folder

This folder replaces the earlier prototype (`ATHAR-interfaces-base`). It runs on
its own: the two data files it needs are copied into `backend/data/`.

When the team updates Phase 3 or 4, copy the new files over those two, or set
`ATHAR_ROOT` to the ATHAR repository path to read them from there directly.

## Phase 5 results

After running Phase 5 (`src/phase5/README.md`), copy
`experiments/phase5/athar_phase5.json` into `backend/data/` and restart the API.
The candidate page then shows the written explanation, each claim with its
validation status and quote, the literature and the confidence indicator, and
the results table shows each candidate's confidence. Without the file, those
sections say Phase 5 has not been run yet.

## Run the API

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Docs: `http://localhost:8000/docs` · Tests: `pytest`

## Run the web application

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. If the API runs on another port:
`$env:VITE_API_URL="http://127.0.0.1:8001/api"` (PowerShell) before `npm run dev`.

## API

| Method | Path | Returns |
| --- | --- | --- |
| GET | `/api/health` | status and number of diseases loaded |
| GET | `/api/diseases?search=` | the 100 explained diseases with tier and validation stats |
| POST | `/api/predictions` | `{disease_id, limit<=10}` → top candidates for that disease |
| GET | `/api/candidates/{disease_id}__{drug_id}` | one candidate with its shared-gene evidence |

Notes on the data:

- `model_score` is the raw final-blend score. It can be negative and is only comparable
  inside one disease list. `relative_score` (0–1) is for drawing bars only.
- Only the 100 diseases in `selected_diseases.csv` are served. Ranking any other
  disease needs the processed graph files, which are not in the repository.
- `explanation`, `claims`, `literature` and `confidence` are filled from `athar_phase5.json` when present.
- Phase 4 saved `mechanisms_of_action` and the source columns as printed Polars
  Series text, and long mechanisms are cut off with "…". The backend cleans the
  format; the cut-off text has to be fixed in `export_explanations.py`.

## Security in this version

- Input validation: disease IDs must match `EFO_/MONDO_` + 7 digits, `limit` is 1–10,
  candidate IDs are parsed against strict patterns (no path traversal).
- CORS limited to the local frontend; no credentials; GET/POST only.
- `nosniff`, `X-Frame-Options: DENY`, `no-referrer` headers on every response.
- Frontend dependencies are pinned to exact versions.
- Still to do before deployment: authentication and authorization, rate limiting,
  audit logging, and usage limits on anything that triggers Phase 5 model calls
  (the prompt-injection defenses themselves live in `src/phase5/guards.py`).
