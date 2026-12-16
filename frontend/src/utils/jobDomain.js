import { formatEducationLabel } from "./scoringRun.js";

export const JOB_TITLE_MAX_LENGTH = 160;
export const MIN_YEARS_EXPERIENCE_MIN = 0;
export const MIN_YEARS_EXPERIENCE_MAX = 50;

export const EDUCATION_LEVEL_OPTIONS = [
  { value: "high_school", label: "High school" },
  { value: "associate", label: "Associate degree" },
  { value: "bachelor", label: "Bachelor's degree" },
  { value: "master", label: "Master's degree" },
  { value: "phd", label: "PhD / Doctorate" },
];

const ALLOWED_EDUCATION_LEVELS = new Set(
  EDUCATION_LEVEL_OPTIONS.map((option) => option.value),
);

const EDUCATION_LABELS = new Map(
  EDUCATION_LEVEL_OPTIONS.map((option) => [option.value, option.label]),
);

export const DEFAULT_JOB_FORM_VALUES = {
  title: "",
  description: "",
  required_skills: [],
  min_years_experience: "0",
  min_education_level: "high_school",
};

const DATE_FORMATTER = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  year: "numeric",
});

export function normalizeRequiredSkills(skills) {
  if (!Array.isArray(skills)) return [];
  const seen = new Set();
  const normalized = [];

  for (const raw of skills) {
    if (typeof raw !== "string") continue;
    const trimmed = raw.trim();
    if (!trimmed) continue;
    const key = trimmed.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    normalized.push(trimmed);
  }

  return normalized;
}

export function addSkillsFromText(existingSkills, rawText) {
  const incoming = typeof rawText === "string"
    ? rawText.split(/[,\n]/).map((item) => item.trim()).filter(Boolean)
    : [];
  return normalizeRequiredSkills([...(Array.isArray(existingSkills) ? existingSkills : []), ...incoming]);
}

export function jobToFormValues(job) {
  if (!job || typeof job !== "object") {
    return { ...DEFAULT_JOB_FORM_VALUES, required_skills: [] };
  }

  const years = Number.isInteger(job.min_years_experience)
    ? String(job.min_years_experience)
    : DEFAULT_JOB_FORM_VALUES.min_years_experience;

  const education = ALLOWED_EDUCATION_LEVELS.has(job.min_education_level)
    ? job.min_education_level
    : DEFAULT_JOB_FORM_VALUES.min_education_level;

  return {
    title: typeof job.title === "string" ? job.title : "",
    description: typeof job.description === "string" ? job.description : "",
    required_skills: normalizeRequiredSkills(job.required_skills),
    min_years_experience: years,
    min_education_level: education,
  };
}

function parseExperienceYears(rawValue) {
  if (typeof rawValue === "number") {
    return Number.isInteger(rawValue) ? rawValue : null;
  }
  if (typeof rawValue !== "string") return null;
  const trimmed = rawValue.trim();
  if (!/^-?\d+$/.test(trimmed)) return null;
  return Number.parseInt(trimmed, 10);
}

export function validateJobForm(values) {
  const input = values ?? {};
  const errors = {};

  const title = typeof input.title === "string" ? input.title.trim() : "";
  if (!title) {
    errors.title = "Job title is required.";
  } else if (title.length > JOB_TITLE_MAX_LENGTH) {
    errors.title = `Job title must be ${JOB_TITLE_MAX_LENGTH} characters or fewer.`;
  }

  const description = typeof input.description === "string" ? input.description.trim() : "";
  if (!description) {
    errors.description = "Job description is required.";
  }

  const parsedYears = parseExperienceYears(input.min_years_experience);
  if (
    parsedYears === null
    || parsedYears < MIN_YEARS_EXPERIENCE_MIN
    || parsedYears > MIN_YEARS_EXPERIENCE_MAX
  ) {
    errors.min_years_experience = `Enter a whole number between ${MIN_YEARS_EXPERIENCE_MIN} and ${MIN_YEARS_EXPERIENCE_MAX}.`;
  }

  const education = typeof input.min_education_level === "string"
    ? input.min_education_level.trim()
    : "";
  if (!ALLOWED_EDUCATION_LEVELS.has(education)) {
    errors.min_education_level = "Select a valid minimum education level.";
  }

  const requiredSkills = normalizeRequiredSkills(input.required_skills);
  const isValid = Object.keys(errors).length === 0;

  return {
    isValid,
    errors,
    payload: isValid
      ? {
          title,
          description,
          required_skills: requiredSkills,
          min_years_experience: parsedYears,
          min_education_level: education,
        }
      : null,
  };
}

export function filterJobs(jobs, { query = "", status = "active" } = {}) {
  if (!Array.isArray(jobs)) return [];
  const normalizedQuery = typeof query === "string" ? query.trim().toLowerCase() : "";

  return jobs.filter((job) => {
    if (!job || typeof job !== "object") return false;
    const isArchived = Boolean(job.is_archived);
    if (status === "active" && isArchived) return false;
    if (status === "archived" && !isArchived) return false;

    if (normalizedQuery) {
      const title = typeof job.title === "string" ? job.title.toLowerCase() : "";
      if (!title.includes(normalizedQuery)) return false;
    }

    return true;
  });
}

export function computeJobMetrics(jobs) {
  if (!Array.isArray(jobs)) {
    return { total: 0, active: 0, archived: 0 };
  }

  let archived = 0;
  for (const job of jobs) {
    if (job?.is_archived) archived += 1;
  }

  const total = jobs.length;
  return {
    total,
    active: total - archived,
    archived,
  };
}

export function formatJobEducationLabel(level) {
  if (EDUCATION_LABELS.has(level)) {
    return EDUCATION_LABELS.get(level);
  }
  const fallback = formatEducationLabel(level);
  return fallback === "not available"
    ? "Not specified"
    : fallback.charAt(0).toUpperCase() + fallback.slice(1);
}

export function formatExperienceRequirement(years) {
  if (typeof years !== "number" || !Number.isFinite(years) || years <= 0) {
    return "No minimum";
  }
  return years === 1 ? "1+ year" : `${years}+ years`;
}

export function formatJobDate(isoString) {
  if (typeof isoString !== "string" || !isoString.trim()) return "—";
  const parsed = new Date(isoString);
  if (Number.isNaN(parsed.getTime())) return "—";
  return DATE_FORMATTER.format(parsed);
}

export const DEFAULT_ORG_MAX_JOBS = 3;

export function deriveJobQuotaSummary(quota, jobs, writable = false) {
  if (quota && typeof quota === "object") {
    const usedCount = Number.isFinite(quota.used_count) ? quota.used_count : 0;
    const activeCount = Number.isFinite(quota.active_count) ? quota.active_count : 0;
    const archivedCount = Number.isFinite(quota.archived_count) ? quota.archived_count : 0;
    const maxJobs = Number.isFinite(quota.max_jobs) ? quota.max_jobs : DEFAULT_ORG_MAX_JOBS;
    const remaining = Number.isFinite(quota.remaining)
      ? quota.remaining
      : Math.max(0, maxJobs - usedCount);
    const canCreate = typeof quota.can_create === "boolean"
      ? quota.can_create
      : Boolean(writable) && usedCount < maxJobs;

    return {
      usedCount,
      activeCount,
      archivedCount,
      maxJobs,
      remaining,
      isAtLimit: usedCount >= maxJobs,
      canCreate,
      loaded: true,
    };
  }

  const metrics = computeJobMetrics(jobs);
  const maxJobs = DEFAULT_ORG_MAX_JOBS;
  const remaining = Math.max(0, maxJobs - metrics.total);
  return {
    usedCount: metrics.total,
    activeCount: metrics.active,
    archivedCount: metrics.archived,
    maxJobs,
    remaining,
    isAtLimit: metrics.total >= maxJobs,
    canCreate: Boolean(writable) && metrics.total < maxJobs,
    loaded: false,
  };
}
