# SA-ZVERSE-AI FastAPI + Supabase Backend

Complete FastAPI backend connected to Supabase (PostgreSQL) for the `SA-ZVERSE-AI-COMBINED` React/Vite frontend, including JWT authentication, Google Drive demo video URL validation, and authenticated Evaluator/Admin playback.

## Project Structure

```text
sa-zverse-ai-backend/
├── app/
│   ├── main.py                     # FastAPI app, CORS, router mounting, /health
│   ├── core/
│   │   ├── config.py               # Pydantic v2 settings (.env)
│   │   └── auth.py                 # bcrypt hashing, PyJWT tokens, role guards
│   ├── models/
│   │   ├── auth.py                 # Login, signup, password-reset, acceptance schemas
│   │   ├── participant.py          # Team, member, project, Drive URL validation
│   │   ├── evaluator.py            # Rubric scores, correction, rank adjustment schemas
│   │   └── admin.py                # Admin dashboard response model
│   ├── routers/
│   │   ├── auth.py                 # /api/auth/*
│   │   ├── participant.py          # /api/participant/*
│   │   ├── evaluator.py            # /api/evaluator/*
│   │   └── admin.py                # /api/admin/dashboard
│   └── services/
│       ├── supabase_client.py      # Service Role Key Supabase singleton
│       ├── drive_service.py        # Drive FILE_ID parser + Service Account stream/preview
│       └── evaluation_logic.py     # 100-mark rubric, tie-breaks, response normalizers
├── scripts/
│   └── seed_users.py               # Seeds sample participant, evaluator, admin accounts
├── tests/
│   └── test_api.py                 # Unit & API tests (mocked Supabase)
├── schema.sql                      # Supabase SQL migration + default domains seed
├── requirements.txt
├── .env.example
└── frontend.env.example
```

## 1. Supabase Setup

1. Create a new Supabase project.
2. Open the **SQL Editor** in Supabase and run the entire [`schema.sql`](./schema.sql) script.
   This creates all 7 tables (`users`, `domains`, `teams`, `team_members`, `projects`, `evaluations`, `rankings`), enables Row-Level Security, and seeds the 6 default AI domains.
3. In Supabase **Project Settings → API**, copy:
   - **Project URL** → `SUPABASE_URL`
   - **service_role secret** → `SUPABASE_SERVICE_ROLE_KEY` (keep strictly on the backend!)

## 2. Backend Setup & Run Locally

```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
# Edit .env with your SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, and JWT_SECRET_KEY
```

Optionally seed demo accounts (`participant@sazverse.dev`, `evaluator@sazverse.dev`, `admin@sazverse.dev`):

```bash
python scripts/seed_users.py
```

Start the FastAPI server with `uvicorn`:

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Open interactive Swagger docs at `http://localhost:8000/docs`.

## 3. Frontend Configuration (`SA-ZVERSE-AI-COMBINED`)

Copy `frontend.env.example` to `SA-ZVERSE-AI-COMBINED/frontend/.env`:

- `VITE_API_BASE_URL=http://localhost:8000`
- `VITE_EVALUATOR_DATA_MODE=api`
- `VITE_PARTICIPANT_AUTH_MODE=api`
- All `VITE_*_ENDPOINT` URLs pointing to `http://localhost:8000/api/...`

Then inside `SA-ZVERSE-AI-COMBINED/frontend`:

```bash
npm install
npm run dev
```

## 4. Google Drive Video Integration

- **Submission (`POST /api/participant/registration`)**:
  Accepts `demo_video_url` or `demoVideoUrl` (either inside `registration` JSON in `multipart/form-data` or in an `application/json` body). Validates:
  - `https://drive.google.com/file/d/<FILE_ID>/...`
  - `https://drive.google.com/open?id=<FILE_ID>`
  Extracts `<FILE_ID>` and stores both `demo_video_url` and `drive_file_id` in `projects`.
- **Authenticated Playback (`GET /api/evaluator/files/{file_id}`)**:
  Requires a valid `evaluator` or `admin` Bearer JWT.
  - If `GOOGLE_SERVICE_ACCOUNT_JSON` or `GOOGLE_SERVICE_ACCOUNT_FILE` is configured, streams bytes directly from Google Drive API (`files.get?alt=media`) with `Range` header support for video scrubbing.
  - If no Service Account is configured (or the file is link-shared), returns `{ "file_id": "...", "mode": "preview", "preview_url": "https://drive.google.com/file/d/<FILE_ID>/preview" }`.

## 5. Quick Endpoint Verification

```bash
# Health check
curl http://localhost:8000/health

# Login as evaluator
curl -X POST http://localhost:8000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"evaluator1","password":"Evaluator@123","role":"evaluator"}'

# Fetch domains
curl http://localhost:8000/api/participant/domains

# Run unit tests
pytest -v
```
