import { extractApiError } from "../api/errorMessage.js";
import { filterScoredCandidates } from "./candidateResults.js";
import { getStaleRunNotice, hasUnscoredResumes } from "./scoringRun.js";

export const SUPPORTED_SCORING_METHOD = "hybrid_v2";

export const HYBRID_V2_DEFAULT_WEIGHTS = {
  skills: 0.4,
  experience: 0.2,
  education: 0.1,
  semantic: 0.3,
};

export const SORT_OPTIONS = [
  { value: "rank", label: "Official rank (backend)" },
  { value: "overall_desc", label: "Overall score (high to low)" },
  { value: "skills_desc", label: "Skills score (high to low)" },
  { value: "experience_desc", label: "Experience score (high to low)" },
  { value: "education_desc", label: "Education score (high to low)" },
  { value: "semantic_desc", label: "Semantic score (high to low)" },
];

const SORT_FIELD_MAP = {
  overall_desc: "overall_score",
  skills_desc: "skills_score",
  experience_desc: "experience_score",
  education_desc: "education_score",
  semantic_desc: "semantic_score",
};

export const DEFAULT_SCREENING_FILTERS = {
  query: "",
  minScore: "",
  educationLevel: "all",
  skillsReview: "all",
  matchedSkill: "",
  sortBy: "rank",
};

export function getEligibleResumes(resumes) {
  if (!Array.isArray(resumes)) return [];
  return resumes.filter((resume) => resume?.status === "done");
}

function numericScoreOrNegInfinity(value) {
  if (value === null || value === undefined || value === "") {
    return Number.NEGATIVE_INFINITY;
  }
  const num = Number(value);
  return Number.isFinite(num) ? num : Number.NEGATIVE_INFINITY;
}

function compareOfficialTieBreak(a, b) {
  const rankA = Number.isFinite(Number(a?.rank)) ? Number(a.rank) : Number.POSITIVE_INFINITY;
  const rankB = Number.isFinite(Number(b?.rank)) ? Number(b.rank) : Number.POSITIVE_INFINITY;
  if (rankA !== rankB) return rankA - rankB;

  const idA = Number.isFinite(Number(a?.resume_id)) ? Number(a.resume_id) : Number.POSITIVE_INFINITY;
  const idB = Number.isFinite(Number(b?.resume_id)) ? Number(b.resume_id) : Number.POSITIVE_INFINITY;
  return idA - idB;
}

export function sortScoredResults(results, sortBy = "rank") {
  if (!Array.isArray(results)) return [];
  const copy = [...results];

  if (!sortBy || sortBy === "rank") {
    return copy.sort(compareOfficialTieBreak);
  }

  const field = SORT_FIELD_MAP[sortBy];
  if (!field) {
    return copy.sort(compareOfficialTieBreak);
  }

  return copy.sort((a, b) => {
    const scoreDiff =
      numericScoreOrNegInfinity(b?.[field]) - numericScoreOrNegInfinity(a?.[field]);
    if (scoreDiff !== 0) return scoreDiff;
    return compareOfficialTieBreak(a, b);
  });
}

export function collectAvailableMatchedSkills(results) {
  if (!Array.isArray(results)) return [];
  const unique = new Map();
  for (const row of results) {
    for (const skill of row?.matched_skills || []) {
      if (typeof skill !== "string" || !skill.trim()) continue;
      const trimmed = skill.trim();
      const key = trimmed.toLocaleLowerCase();
      if (!unique.has(key)) {
        unique.set(key, trimmed);
      }
    }
  }
  return Array.from(unique.values()).sort((a, b) => a.localeCompare(b));
}

export function filterAndSortScoredResults(
  results,
  filters = DEFAULT_SCREENING_FILTERS,
  { reviewedByResumeId } = {},
) {
  if (!Array.isArray(results)) return [];

  const activeFilters = { ...DEFAULT_SCREENING_FILTERS, ...(filters ?? {}) };
  let filtered = filterScoredCandidates(
    results,
    activeFilters.query || "",
    activeFilters.minScore || "",
  );

  if (activeFilters.educationLevel && activeFilters.educationLevel !== "all") {
    filtered = filtered.filter((row) => {
      if (activeFilters.educationLevel === "not_extracted") {
        return !row.education_level;
      }
      return row.education_level === activeFilters.educationLevel;
    });
  }

  if (activeFilters.matchedSkill) {
    const needle = activeFilters.matchedSkill.trim().toLocaleLowerCase();
    filtered = filtered.filter((row) =>
      Array.isArray(row.matched_skills)
      && row.matched_skills.some(
        (skill) => typeof skill === "string" && skill.trim().toLocaleLowerCase() === needle,
      ),
    );
  }

  if (
    reviewedByResumeId instanceof Map
    && (activeFilters.skillsReview === "reviewed" || activeFilters.skillsReview === "unreviewed")
  ) {
    const wantReviewed = activeFilters.skillsReview === "reviewed";
    filtered = filtered.filter(
      (row) => Boolean(reviewedByResumeId.get(row.resume_id)) === wantReviewed,
    );
  }

  return sortScoredResults(filtered, activeFilters.sortBy);
}

export function toggleShortlistSelection(selectedIds, resumeId) {
  const next = new Set(selectedIds instanceof Set ? selectedIds : []);
  if (next.has(resumeId)) {
    next.delete(resumeId);
  } else {
    next.add(resumeId);
  }
  return next;
}

export function pruneShortlistSelection(selectedIds, results) {
  if (!(selectedIds instanceof Set) || selectedIds.size === 0) {
    return new Set();
  }
  const validIds = new Set(
    (Array.isArray(results) ? results : []).map((row) => row?.resume_id),
  );
  const next = new Set();
  for (const id of selectedIds) {
    if (validIds.has(id)) next.add(id);
  }
  return next;
}

export function getSelectedResults(results, selectedIds) {
  if (!Array.isArray(results) || !(selectedIds instanceof Set) || selectedIds.size === 0) {
    return [];
  }
  return sortScoredResults(
    results.filter((row) => selectedIds.has(row?.resume_id)),
    "rank",
  );
}

export function classifyLatestRunError(error) {
  const parsed = extractApiError(error, "Unable to load the latest scoring run.");
  const detail = typeof error?.response?.data?.detail === "string"
    ? error.response.data.detail
    : "";

  if (parsed.status === 404) {
    if (detail === "No scoring run yet for this job") {
      return { kind: "no_run", staleNotice: "", message: "" };
    }
    const staleNotice = getStaleRunNotice(detail);
    if (staleNotice) {
      return { kind: "stale", staleNotice, serverDetail: detail, message: "" };
    }
  }

  return { kind: "error", staleNotice: "", message: parsed.message };
}

export function resolveScoringStaleness({
  run,
  completedResumeCount = 0,
  serverStaleNotice = "",
  localStaleFlag = false,
}) {
  if (serverStaleNotice) {
    return { isStale: true, reason: serverStaleNotice };
  }
  if (localStaleFlag && run !== null) {
    return {
      isStale: true,
      reason:
        "Job requirements or resume data changed since the last scoring run. Run screening again to refresh rankings.",
    };
  }
  if (hasUnscoredResumes(run, completedResumeCount)) {
    return {
      isStale: true,
      reason:
        "New completed resumes are available that were not included in the last scoring run. Run screening again to include them.",
    };
  }
  return { isStale: false, reason: "" };
}

export function formatScoreValue(score) {
  if (score === null || score === undefined || score === "") return "—";
  const num = Number(score);
  if (!Number.isFinite(num)) return "—";
  return num.toFixed(1);
}

export function formatWeightPercent(weight) {
  if (weight === null || weight === undefined || weight === "") return "—";
  const num = Number(weight);
  if (!Number.isFinite(num)) return "—";
  return `${Math.round(num * 100)}%`;
}
