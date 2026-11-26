# Synthetic Dataset Relevance Rubric (`synthetic-it-roles-v2`)

**Pinned Experience Reference Date (`as_of`):** `2026-11-22`

## 1. Decision Definition

Assign a binary shortlist relevance label for each `(posting_id, cv_id)` pair from the job posting and CV text alone:
- `1`: Suitable for interview shortlisting for this specific role based on documented evidence.
- `0`: Not suitable for interview shortlisting based on documented evidence.

## 2. Skill-Evidence Tiers

1. **Demonstrated professional skill:** Applied in paid work or formal internships with concrete deliverables (full credit).
2. **Demonstrated freelance/open-source/shipped skill:** Applied in verifiable client or shipped work with clear individual ownership (full credit).
3. **Demonstrated academic project skill:** Concrete coursework or personal project deliverables with clear individual ownership (valid where postings accept project work; do not miscount as paid commercial tenure).
4. **Prose-only skill evidence (no `SKILLS` heading):** Concrete technical deliverables inside `EXPERIENCE` or `PROJECTS` prose count fully; vague claims do not.
5. **Unsupported keyword-list skill:** Appears only inside a `SKILLS` list with zero supporting tasks, projects, or coursework — must **not** justify `1` on its own.
6. **Familiarity-only skill:** Qualified as *"familiar with"*, *"exposure to"*, or *"basic awareness"* — minimal/no standalone credit.
7. **Explicitly negated or disclaimed skill:** Explicitly stated as absent, not used, or planned for future learning — zero credit.
8. **Aliases and equivalents:** Do not penalize established aliases or equivalents (`JS`/`JavaScript`, `TS`/`TypeScript`, `Postgres`/`PostgreSQL`, `sklearn`/`scikit-learn`, `ML`/`Machine Learning`) when backed by concrete work.

## 3. Required vs. Preferred Skills

- **Required vs. Preferred Skills:** Only `required_skills` and practical role readiness decide `1` vs. `0`. Never assign `0` solely for lacking `preferred_skills`, and never let `preferred_skills` excuse missing core `required_skills`. Record observed preferred skills separately in `notes`.

## 4. Experience & Date Calculation (`2026-11-22`)

- Compute ongoing roles (`Present`, `Current`, `Ongoing`, `Now`) up to **`2026-11-22`**.
- Merge overlapping concurrent roles on calendar time without double-counting overlapping months.
- Exclude unrelated non-technical occupations, career breaks/sabbaticals, and academic project durations from paid commercial tenure.
- For undated roles or qualitative durations, never invent tenure; note omitted dates explicitly and reflect uncertainty in `confidence`.

## 5. Education Handling

- **Missing education section:** Treat as `unknown`, **not** an automatic `0`.
- Undated completed degrees count as valid completed credentials (note unverified year).
- In-progress degrees credit completed coursework with pending completion noted (`confidence` `"medium"` or `"low"` when borderline).
- Unrelated higher degrees (`MBA`, `PhD`) do not substitute for missing required technical skills.

## 6. Unsupported Self-Reported Experience Claims

- **Unsupported Self-Reported Experience Claims:** When summary headers claim seniority or years contradicted by dated work history, decide strictly from verifiable dated responsibilities and concrete artifacts, document the contradiction in `notes`, and lower `confidence`.

## 7. Team vs. Individual Attribution

- In team or group projects, credit only tasks and deliverables explicitly attributed to the candidate.

## 8. Schema `2.0` Enums & Audit Columns

- `label`: `"0"` or `"1"` (no `"uncertain"` label).
- `confidence`: `"high"`, `"medium"`, or `"low"`.
- `review_status`: `"pending"` or `"reviewed"`.
- `disagreement_status`: `""`, `"none"`, `"agreed"`, or `"disputed"`.
- `adjudication_status`: `""`, `"not_needed"`, `"pending"`, or `"adjudicated"`.
- `notes`: Non-empty evidence-based explanation per reviewed row.
