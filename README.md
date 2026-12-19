# Smart Resume Screener

An explainable, AI-assisted candidate screening application. Recruiters create job descriptions, upload resumes, and get a ranked list of candidates where every score comes with a breakdown and a plain-language explanation.

**Stack:** React 19 · FastAPI · PostgreSQL · Redis/RQ · spaCy · sentence-transformers (`all-MiniLM-L6-v2`)

> **Note:** No public hosted version is maintained. Run the app locally with Docker Compose (recommended) or with local development servers.

## Table of Contents

- [How Scoring Works](#how-scoring-works)
- [Tech Stack](#tech-stack)
- [Prerequisites](#prerequisites)
- [Quick Start (Docker Compose)](#quick-start-docker-compose)
- [Local Development](#local-development)
- [Demo Accounts & Walkthrough](#demo-accounts--walkthrough)
- [Quotas](#quotas)
- [Useful Commands](#useful-commands)

## How Scoring Works

Candidates are ranked with the `hybrid_v2` scoring model, a weighted blend of four components:

| Component | Weight |
| --- | --- |
| Skills matching | 40% |
| Semantic similarity | 30% |
| Experience matching | 20% |
| Education matching | 10% |

Each screening result includes the per-component breakdown and an explanation, and the ranked list can be exported to CSV. Screening runs as a background job (Redis/RQ), so the API stays responsive while resumes are scored.

## Tech Stack

| Layer | Technology |
| --- | --- |
| Frontend | React 19, Vite 8, Tailwind CSS, Nginx 1.27 (Docker) |
| Backend | Python 3.14, FastAPI, Alembic |
| Data & queue | PostgreSQL 16, Redis 7, RQ |
| AI / NLP | spaCy, `sentence-transformers/all-MiniLM-L6-v2` |

## Prerequisites

**All setups:** Git, Docker Engine or Docker Desktop, Docker Compose v2

**Local development only:** Python 3.14, Node.js 22+, npm

Clone the repository:

```bash
git clone https://github.com/vi3am/smart_resume_screener.git
cd smart_resume_screener
```

## Setup Options

| | Option A: Docker Compose | Option B: Local Development |
| --- | --- | --- |
| **Best for** | Quick demos, full-stack setup | Active development and debugging |
| **PostgreSQL 16 & Redis 7** | Docker | Docker |
| **Backend & RQ worker** | Docker containers | Local Python processes |
| **Frontend** | Nginx production build (Docker) | Vite dev server |

## Quick Start (Docker Compose)

### 1. Configure environment variables

```bash
cp .env.example .env
```

Edit `.env`:

```env
POSTGRES_USER=your_database_user
POSTGRES_PASSWORD=your_alphanumeric_password   # letters and digits only (it is embedded in the database URL)
POSTGRES_DB=resume_screener
JWT_SECRET_KEY=your_generated_secret_key       # generate with: openssl rand -hex 32
SEED_RECRUITER_PASSWORD=your_16plus_char_pass  # 16-72 UTF-8 bytes
```

### 2. Build and start

```bash
docker compose up --build -d
```

This builds the images, caches the ML/NLP models, starts PostgreSQL and Redis, runs Alembic migrations, and launches the API, the worker, and the web frontend.

### 3. Seed demo data (optional)

> **Warning:** The seed script is destructive (hence the flag). Only run it against a development database.

```bash
docker compose exec -e ALLOW_DESTRUCTIVE_SEED=1 api python -m app.seed
```

It creates 2 organizations, 4 users, 5 jobs, 12 resumes, and 3 pre-scored runs. The *Frontend Developer* job is intentionally left unscored so you can try live screening.

### 4. Open the app

| Service | URL |
| --- | --- |
| Frontend | http://localhost:5173 |
| Backend API | http://localhost:8000 |
| API docs (Swagger) | http://localhost:8000/docs |

## Local Development

### 1. Start infrastructure

`docker-compose.yml` validates the database and JWT variables for every service, so create the root `.env` first:

```bash
cp .env.example .env
# Edit .env: set POSTGRES_USER, POSTGRES_PASSWORD, POSTGRES_DB, JWT_SECRET_KEY
docker compose up -d db redis
```

PostgreSQL is exposed on `localhost:5433` and Redis on `localhost:6379`.

### 2. Configure the backend

```bash
cp backend/.env.example backend/.env
```

Edit `backend/.env`. The database credentials must match the root `.env`, and `JWT_SECRET_KEY` must be at least 32 characters when `DEBUG=False`:

```env
JWT_SECRET_KEY=your_generated_secret_key
DATABASE_URL=postgresql://your_database_user:your_database_password@localhost:5433/resume_screener
RESUME_QUEUE_REDIS_URL=redis://localhost:6379/0
COOKIE_SECURE=false
```

### 3. Install dependencies and migrate

```bash
# Backend
cd backend
python3.14 -m venv .venv
source .venv/bin/activate
pip install --index-url https://download.pytorch.org/whl/cpu torch==2.14.0
pip install -r requirements.txt
alembic upgrade head

# Optional: seed demo data (destructive, development only)
ALLOW_DESTRUCTIVE_SEED=1 SEED_RECRUITER_PASSWORD="your-16plus-char-password" python -m app.seed

# Frontend
cd ../frontend
npm ci
cd ..
```

### 4. Run the three processes (one terminal each)

**Terminal 1: API**

```bash
cd backend && COOKIE_SECURE=false .venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

**Terminal 2: RQ worker**

```bash
cd backend && .venv/bin/python -m app.worker
```

**Terminal 3: Frontend**

```bash
cd frontend && npm run dev
```

Open http://localhost:5173 (API docs at http://localhost:8000/docs).

## Demo Accounts & Walkthrough

Demo accounts exist only if you ran the seed script. All of them use the `SEED_RECRUITER_PASSWORD` from your `.env`.

| Email | Organization | Role |
| --- | --- | --- |
| `recruiter@example.com` | Smart Hiring Labs, CloudScale Engineering | Owner / Admin |
| `admin@example.com` | Smart Hiring Labs, CloudScale Engineering | Admin / Owner |
| `hiring.recruiter@example.com` | Smart Hiring Labs | Recruiter |
| `viewer@example.com` | Smart Hiring Labs | Viewer |

### Quick test flow

1. **Sign in** at `/login` as `recruiter@example.com`. One-time codes are printed to the API logs when `EMAIL_PROVIDER=console` and `ALLOW_CONSOLE_OTP=true` (see `docker compose logs -f api`).
2. **Select a workspace:** choose **Smart Hiring Labs** on `/select-organization` to see workspace metrics on `/workspace`.
3. **Inspect pre-scored results:** go to `/jobs`, open **Senior Backend Engineer**, then **Screening & Ranking** to see score breakdowns, explanations, and CSV export.
4. **Run live screening:** open **Frontend Developer (React / TypeScript)** and click **Run screening** to execute `hybrid_v2` scoring.

## Quotas

| Limit | Default | Setting |
| --- | --- | --- |
| Organizations owned per regular user | 1 | `USER_MAX_OWNED_ORGANIZATIONS` |
| Job descriptions per organization (active + archived) | 3 | `ORG_MAX_JOBS` |

> **Heads-up:** The seed script puts 4 jobs under **Smart Hiring Labs**, which is already above the default `ORG_MAX_JOBS=3`. To create another job in that organization, delete an existing one or raise `ORG_MAX_JOBS` in `.env` / `backend/.env`.

## Useful Commands

```bash
docker compose ps                 # container status
docker compose logs -f api        # API logs (including console OTP codes)
docker compose logs -f worker     # background worker logs
docker compose down               # stop all services
docker compose down -v            # stop services AND delete database volumes (data loss)
```

Generate a standalone bcrypt password hash without creating a user:

```bash
docker compose exec api python -m app.ops_admin.hash_password
```
