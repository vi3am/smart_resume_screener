# Smart Resume Screener

An explainable AI-powered candidate screening application built with **React**, **FastAPI**, **PostgreSQL**, **Redis/RQ**, **spaCy**, and **sentence-transformers (`all-MiniLM-L6-v2`)**.

### Explainable `hybrid_v2` Scoring
* **40%** — Skills matching
* **30%** — Semantic similarity
* **20%** — Experience matching
* **10%** — Education matching

> **Note:** No public hosted version is maintained. Run the application locally using **Docker Compose** (recommended) or **Local Development** servers.

---

## Prerequisites

* **Required for all setups:** Git, Docker Engine / Desktop, Docker Compose v2
* **Additional for Local Development:** Python 3.14, Node.js 22+, npm

### Clone the Repository
```bash
git clone https://github.com/vi3am/smart_resume_screener.git
cd smart_resume_screener
```

---

## Installation & Setup

| Component | Option A: Docker Compose (Recommended) | Option B: Local Development |
| :--- | :--- | :--- |
| **Best For** | Quick demos & full-stack setup | Active development & debugging |
| **PostgreSQL 16 & Redis 7** | Docker | Docker |
| **Backend & RQ Worker** | Docker containers | Local Python processes |
| **Frontend** | Nginx production build (Docker) | Vite dev server |

---

### Option A: Docker Compose (Recommended)

#### 1. Configure Environment Variables
```bash
cp .env.example .env
```
Edit `.env` and set your credentials:
```env
POSTGRES_USER=your_database_user
POSTGRES_PASSWORD=your_alphanumeric_password   # Letters & digits only
POSTGRES_DB=resume_screener
JWT_SECRET_KEY=your_generated_secret_key       # Generate via: openssl rand -hex 32
SEED_RECRUITER_PASSWORD=your_16plus_char_pass  # 16–72 UTF-8 bytes
```

#### 2. Build & Start Services
```bash
docker compose up --build -d
```
This automatically builds images, caches ML/NLP models, starts PostgreSQL and Redis, runs Alembic migrations, and launches the API, worker, and web frontend.

#### 3. Seed Demo Data *(Optional)*
Populates 2 organizations, 4 users, 5 jobs, 12 resumes, and 3 pre-scored runs (leaving *Frontend Developer* unscored for live testing):
```bash
docker compose exec -e ALLOW_DESTRUCTIVE_SEED=1 api python -m app.seed
```

#### 4. Access the App
* **Frontend:** http://localhost:5173
* **Backend API:** http://localhost:8000
* **API Docs (Swagger):** http://localhost:8000/docs

<details>
<summary><strong>Useful Docker Commands</strong></summary>

```bash
docker compose ps                 # Check container status
docker compose logs -f api        # View API logs (and console OTP codes)
docker compose logs -f worker     # View background worker logs
docker compose down               # Stop all services
docker compose down -v            # Stop services and wipe database volumes
```
</details>

---

### Option B: Local Development

#### 1. Configure Root `.env` & Start Infrastructure (PostgreSQL & Redis)
`docker-compose.yml` validates required database and JWT variables across services, so create `.env` first:
```bash
cp .env.example .env
# Edit .env and set POSTGRES_USER, POSTGRES_PASSWORD, POSTGRES_DB, and JWT_SECRET_KEY
docker compose up -d db redis
```
*(Runs PostgreSQL on `localhost:5433` and Redis on `localhost:6379`)*

#### 2. Configure Backend Environment
```bash
cp backend/.env.example backend/.env
```
Update `backend/.env` so its database credentials match root `.env` (keep `JWT_SECRET_KEY` at 32+ characters if `DEBUG=False`):
```env
JWT_SECRET_KEY=your_generated_secret_key
DATABASE_URL=postgresql://your_database_user:your_database_password@localhost:5433/resume_screener
RESUME_QUEUE_REDIS_URL=redis://localhost:6379/0
COOKIE_SECURE=false
```

#### 3. Install Dependencies & Run Migrations
```bash
# Backend setup
cd backend
python3.14 -m venv .venv
source .venv/bin/activate
pip install --index-url https://download.pytorch.org/whl/cpu torch==2.14.0
pip install -r requirements.txt
alembic upgrade head

# Optional: Seed demo data
ALLOW_DESTRUCTIVE_SEED=1 SEED_RECRUITER_PASSWORD="your-16plus-char-password" python -m app.seed

# Frontend setup
cd ../frontend
npm ci
cd ..
```

#### 4. Start Application Servers (3 Terminals)
* **Terminal 1 — FastAPI Backend:**
  ```bash
  cd backend && COOKIE_SECURE=false .venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8000
  ```
* **Terminal 2 — RQ Background Worker:**
  ```bash
  cd backend && .venv/bin/python -m app.worker
  ```
* **Terminal 3 — React Frontend:**
  ```bash
  cd frontend && npm run dev
  ```

Access the app at **http://localhost:5173** (API docs at **http://localhost:8000/docs**).

---

## Demo Accounts & Walkthrough

All demo accounts use the `SEED_RECRUITER_PASSWORD` set in your `.env` file:

| Email | Organization | Role |
| :--- | :--- | :--- |
| `recruiter@example.com` | Smart Hiring Labs / CloudScale Engineering | Owner / Admin |
| `admin@example.com` | Smart Hiring Labs / CloudScale Engineering | Admin / Owner |
| `hiring.recruiter@example.com` | Smart Hiring Labs | Recruiter |
| `viewer@example.com` | Smart Hiring Labs | Viewer |

### Quick Test Flow
1. **Sign In:** Go to `/login` and sign in as `recruiter@example.com` (OTP codes print to API logs when `EMAIL_PROVIDER=console` and `ALLOW_CONSOLE_OTP=true`).
2. **Select Workspace:** Choose **Smart Hiring Labs** on `/select-organization` to view workspace metrics on `/workspace`.
3. **Inspect Pre-Scored Results:** Go to `/jobs` → **Senior Backend Engineer** → **Screening & Ranking** to view score breakdowns, explanations, and CSV export.
4. **Run Live Screening:** Open **Frontend Developer (React / TypeScript)** and click **Run screening** to execute live `hybrid_v2` scoring.

> **Workspace & Job Quotas:** By default, each regular user can own up to **1 organization** (`USER_MAX_OWNED_ORGANIZATIONS=1`, created directly on `/onboarding`) and each organization can have up to **3 job descriptions** (`ORG_MAX_JOBS=3`, counting active + archived). Note that `app.seed` populates **4** jobs under **Smart Hiring Labs** for demo screening, so creating a new job there requires deleting existing jobs below the limit or raising `ORG_MAX_JOBS` in `.env` / `backend/.env`.

*(Optional)* Generate a standalone bcrypt password hash without creating a user via:
```bash
docker compose exec api python -m app.ops_admin.hash_password
```

---

## Tech Stack

* **Frontend:** React 19, Vite 8, Tailwind CSS, Nginx 1.27
* **Backend:** Python 3.14, FastAPI, Alembic
* **Data & Queue:** PostgreSQL 16, Redis 7, RQ
* **AI / NLP:** spaCy, `sentence-transformers/all-MiniLM-L6-v2`
