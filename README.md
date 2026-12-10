# Smart Resume Screener

AI-powered candidate screening application built with React, Vite, FastAPI, PostgreSQL, Redis/RQ, spaCy, and `sentence-transformers/all-MiniLM-L6-v2` (`hybrid_v2` scoring: 40% skills, 20% experience, 10% education, 30% semantic similarity).

## Installation and Setup

**Hosted version**
No public hosted deployment is currently maintained; run the application locally using Docker Compose (full stack) or local development servers.

**Prerequisites**
- **Git**
- **Docker** and **Docker Compose** (provides PostgreSQL `16` and Redis `7`, or runs the entire 6-service stack: `db`, `redis`, `migrate`, `api`, `worker`, `web`)
- For local (non-containerized) development:
  - **Python 3.14** (tested on `3.14.7`)
  - **Node.js 22+** and **npm** (React `19` / Vite `8` frontend)

### 1. Clone the repository and install dependencies

Clone the repository and enter the project directory:

```bash
git clone https://github.com/vi3am/smart_resume_screener.git
cd smart_resume_screener
```

Choose either Docker Compose or local dependency installation:

- **Option A — Docker Compose (recommended for full-stack demo):**
  No local Python or Node installation is required; `backend/Dockerfile` and `frontend/Dockerfile` install all dependencies and cache `en_core_web_sm` and `all-MiniLM-L6-v2` during build.

- **Option B — Local development setup:**

  **Backend (`backend/`):**
  ```bash
  cd backend
  python3.14 -m venv .venv
  source .venv/bin/activate
  pip install --index-url https://download.pytorch.org/whl/cpu torch==2.14.0
  pip install -r requirements.txt
  cd ..
  ```

  **Frontend (`frontend/`):**
  ```bash
  cd frontend
  npm ci
  cd ..
  ```

### 2. Configuration, database setup, and sample data

1. **Create environment configuration files:**
   - For **Docker Compose** (repo root):
     ```bash
     cp .env.example .env
     ```
     Update `.env` with `POSTGRES_USER`, `POSTGRES_PASSWORD` (letters and digits only), `POSTGRES_DB=resume_screener`, `JWT_SECRET_KEY` (generate with `openssl rand -hex 32`), and `SEED_RECRUITER_PASSWORD` (16–72 UTF-8 bytes if seeding sample data).

   - For **local development** (`backend/.env`):
     ```bash
     cp backend/.env.example backend/.env
     ```
     In `backend/.env`, set a strong `JWT_SECRET_KEY` and verify `DATABASE_URL` matches your PostgreSQL credentials (default Docker Compose port is `localhost:5433`, database `resume_screener`) and `RESUME_QUEUE_REDIS_URL=redis://localhost:6379/0`. Set `COOKIE_SECURE=false` when running locally over HTTP at `http://localhost:5173`.

2. **Initialize the database and run migrations:**
   - **Docker Compose:** Migrations (`alembic upgrade head`) run automatically when the `api` container starts.
   - **Local development:** Start PostgreSQL and Redis containers, then apply Alembic migrations:
     ```bash
     docker compose up -d db redis
     cd backend
     .venv/bin/alembic upgrade head
     cd ..
     ```

3. **Seed sample workflow data (optional):**
   Populate a multi-organization demo workflow (4 verified users, 2 organizations, 1 pending invitation, 5 jobs including 1 archived posting, 12 resumes including 1 failed scanned PDF, 5 upload batches, and 3 pre-scored `hybrid_v2` runs while leaving `Frontend Developer (React / TypeScript)` unscored to test live screening):

   - **Docker Compose** (after starting the stack in Step 3):
     ```bash
     docker compose exec -e ALLOW_DESTRUCTIVE_SEED=1 -e SEED_RECRUITER_PASSWORD="your-16plus-char-password" api python -m app.seed
     ```
   - **Local development:**
     ```bash
     cd backend
     ALLOW_DESTRUCTIVE_SEED=1 SEED_RECRUITER_PASSWORD="your-16plus-char-password" .venv/bin/python -m app.seed
     cd ..
     ```

   *(Note: If the HuggingFace embedding model is already cached locally, add `HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1` before the seed command.)*

   Seeded accounts (all share the `SEED_RECRUITER_PASSWORD` you configure):
   - `recruiter@example.com` — Owner in **Smart Hiring Labs**, Admin in **CloudScale Engineering**
   - `admin@example.com` — Admin in **Smart Hiring Labs**, Owner in **CloudScale Engineering**
   - `hiring.recruiter@example.com` — Recruiter in **Smart Hiring Labs**
   - `viewer@example.com` — Viewer in **Smart Hiring Labs**

### 2.1 Backend Admin Setup (Optional)

The backend includes an administrative password hashing utility for generating secure password hashes.

**Option A — Local development:**

```bash
cd backend
.venv/bin/python -m app.ops_admin.hash_password
```

**Option B — Docker Compose:**

```bash
docker compose exec api python -m app.ops_admin.hash_password
```

The utility prompts you to enter a password and generates its corresponding secure hash.

**Important:**
- Never commit plaintext passwords or generated password hashes to Git.
- Store administrative credentials securely.
- This command only generates a password hash. It does not automatically create an administrator account or grant administrative permissions.


### 3. Start the application

- **Option A — Full Docker Compose stack (`db`, `redis`, `migrate`, `api`, `worker`, `web`):**
  ```bash
  docker compose up --build -d
  ```

- **Option B — Local development servers** (three terminals, with `db` and `redis` running from Step 2):

  **Terminal 1 — FastAPI backend (`http://127.0.0.1:8000`):**
  ```bash
  cd backend
  COOKIE_SECURE=false .venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8000
  ```

  **Terminal 2 — RQ background resume worker:**
  ```bash
  cd backend
  .venv/bin/python -m app.worker
  ```

  **Terminal 3 — Vite frontend dev server (`http://localhost:5173`):**
  ```bash
  cd frontend
  npm run dev
  ```

### 4. Open the application and expected screen

Open **[http://localhost:5173](http://localhost:5173)** in your browser (and optionally **[http://localhost:8000/docs](http://localhost:8000/docs)** to inspect the Swagger API documentation).

What should appear:
1. **Landing page (`/`):** The **Smart Resume Screener** overview featuring **Sign In** and **Register** navigation links.
2. **Sign in (`/login`) & Organization selector (`/select-organization`):** Clicking **Sign In** and logging in with `recruiter@example.com` and your `SEED_RECRUITER_PASSWORD` (or registering a new recruiter) displays **Select an organization** showing **Smart Hiring Labs** (Owner) and **CloudScale Engineering** (Admin). When running with `EMAIL_PROVIDER=console` (the local demo default), OTP verification codes for new registrations, password resets, or 2FA are printed to backend logs (`docker compose logs -f api` for Docker, or Terminal 1 stdout for local development).
3. **Workspace overview (`/workspace`):** Selecting **Smart Hiring Labs** opens the dashboard with workspace KPIs (**Total jobs: 4 / 3 active**, **Team members: 4 / 1 pending**, tracked skills summary, skill coverage chart, and pending invitations).
4. **Screening workflow (`/jobs`):**
   - Filter between **Active (3)** and **Archived (1)** (`Legacy QA Specialist (2025 Cohort)`).
   - Open **Senior Backend Engineer** to inspect parsed PDF/DOCX resumes (`4 Completed`, `1 Failed` scanned PDF with OCR error guidance) in the **Resumes** tab and view the pre-scored `hybrid_v2` ranking table, component score breakdown, and **Export shortlist CSV** on **Screening & ranking**.
   - Open **Frontend Developer (React / TypeScript)** and click **Run screening** to execute live `hybrid_v2` scoring in the UI, or use the sidebar **Workspace** switcher to view **CloudScale Engineering**.
