# ATHAR Web (أثر) — v0.3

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
python -m app.create_admin      # first time only: create the first admin
uvicorn app.main:app --reload --port 8000
```

## Accounts and roles

Everything except `/api/health` needs a signed-in user. There is no sign-up
page: the first admin is created from the terminal with `python -m app.create_admin`,
and admins create every other account from the **Accounts** page. Everyone can change their own username and password on the **Profile** page.

| | User | Admin |
| --- | --- | --- |
| Search diseases, rankings, explanations, claims, literature | ✓ | ✓ |
| Change own password | ✓ | ✓ |
| Create accounts, change roles, disable, unlock, reset passwords | | ✓ |
| Read the activity log (sign-ins and account changes) | | ✓ |

Accounts live in `backend/data/athar_users.db` (SQLite, created automatically,
never committed). Set `ATHAR_DB_PATH` to keep it elsewhere.

- **Password storage:** Argon2id (`argon2-cffi`). Every hash has its own random
  16-byte salt stored inside the hash string, so equal passwords get different
  hashes. Passwords need at least 10 characters and must not contain the username.
- **Temporary passwords:** a new or reset account must choose its own password
  at first sign-in before it can use anything else.
- **Sessions:** a random 256-bit token in an `HttpOnly`, `Secure`,
  `SameSite=Strict` cookie that expires after 8 hours. The database stores only
  its SHA-256, and sign-out deletes it on the server. A password change,
  reset or disabled account ends that user's other sessions.
- **Brute force:** 5 wrong passwords lock an account for 15 minutes; one IP gets
  20 sign-in attempts per 5 minutes. Every failure returns the same message,
  so it does not reveal whether a username exists.
- **Roles** are checked by the API on every request (`require_user`,
  `require_admin`), not only hidden in the interface. An admin cannot demote or
  disable their own account, so at least one admin always remains.
- **Cross-site requests:** besides `SameSite=Strict`, any request that changes
  data from an origin other than the frontend is refused.
- **Audit log:** sign-ins, failures, lockouts and account changes with time,
  user and IP. Passwords are never logged.

Browsers accept `Secure` cookies on `http://localhost`. If you open the site
through another plain-HTTP address, set `ATHAR_COOKIE_SECURE=0` for testing only.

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
| GET | `/api/health` | status and number of diseases loaded (public) |
| POST | `/api/auth/login` · `/api/auth/logout` · `/api/auth/change-password` · `/api/auth/change-username` | sign in, sign out, change own password or username |
| GET | `/api/auth/me` | the signed-in user |
| GET, POST | `/api/admin/users` | list or create accounts (admin) |
| PATCH | `/api/admin/users/{id}` | role, enable/disable, unlock (admin) |
| POST | `/api/admin/users/{id}/reset-password` | set a new temporary password (admin) |
| GET | `/api/admin/audit?limit=` | activity log (admin) |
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
- Sign-in, roles, sessions and audit logging: see *Accounts and roles* above.
- CORS limited to the local frontend, with credentials for the session cookie.
- `nosniff`, `X-Frame-Options: DENY`, `no-referrer` and `Cache-Control: no-store` on every response.
- Frontend dependencies are pinned to exact versions.
- Still to do before deployment: HTTPS, and usage limits on anything that triggers Phase 5 model calls
  (the prompt-injection defenses themselves live in `src/phase5/guards.py`).
