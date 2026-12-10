import { formatJobEducationLabel, normalizeRequiredSkills } from "./jobDomain.js";
import { canWriteJobs } from "./rolePermissions.js";

export const MAX_RESUME_SKILLS = 50;
export const MAX_RESUME_SKILL_LENGTH = 80;

const RESUME_STATUS_META = {
  queued: {
    label: "Queued",
    variant: "info",
    description: "Waiting in the background processing queue.",
  },
  processing: {
    label: "Processing",
    variant: "warning",
    description: "Extracting text and candidate fields in the background.",
  },
  done: {
    label: "Completed",
    variant: "success",
    description: "Text extraction and structured parsing finished.",
  },
  failed: {
    label: "Failed",
    variant: "danger",
    description: "Processing could not be completed. Review the failure reason.",
  },
};

export function getResumeStatusMeta(status) {
  if (typeof status === "string" && status in RESUME_STATUS_META) {
    return RESUME_STATUS_META[status];
  }
  return {
    label: typeof status === "string" && status.trim() ? status : "Unknown",
    variant: "neutral",
    description: "Status reported by the server.",
  };
}

export function parseResumeDataSafe(parsedData) {
  let obj = parsedData;
  if (typeof obj === "string") {
    try {
      obj = JSON.parse(obj);
    } catch {
      obj = null;
    }
  }

  if (!obj || typeof obj !== "object" || Array.isArray(obj)) {
    return {
      hasParsedObject: false,
      name: null,
      email: null,
      phone: null,
      skills: [],
      skills_reviewed: false,
      years_experience: null,
      education_level: null,
      education_in_progress: null,
      parse_warnings: [],
    };
  }

  const skills = Array.isArray(obj.skills)
    ? obj.skills.filter((s) => typeof s === "string" && s.trim()).map((s) => s.trim())
    : [];

  const parseWarnings = Array.isArray(obj.parse_warnings)
    ? obj.parse_warnings.filter((w) => typeof w === "string" && w.trim()).map((w) => w.trim())
    : [];

  const yearsExperience =
    typeof obj.years_experience === "number" && Number.isFinite(obj.years_experience)
      ? obj.years_experience
      : null;

  return {
    hasParsedObject: true,
    name: typeof obj.name === "string" && obj.name.trim() ? obj.name.trim() : null,
    email: typeof obj.email === "string" && obj.email.trim() ? obj.email.trim() : null,
    phone: typeof obj.phone === "string" && obj.phone.trim() ? obj.phone.trim() : null,
    skills,
    skills_reviewed: Boolean(obj.skills_reviewed),
    years_experience: yearsExperience,
    education_level:
      typeof obj.education_level === "string" && obj.education_level.trim()
        ? obj.education_level.trim()
        : null,
    education_in_progress:
      typeof obj.education_in_progress === "string" && obj.education_in_progress.trim()
        ? obj.education_in_progress.trim()
        : null,
    parse_warnings: parseWarnings,
  };
}

export function hasParseWarnings(resume, parsed) {
  return Boolean(
    resume?.status === "done"
    && Array.isArray(parsed?.parse_warnings)
    && parsed.parse_warnings.length > 0,
  );
}

export function validateResumeSkills(skills) {
  if (!Array.isArray(skills)) {
    return { isValid: false, error: "Skills must be a list.", skills: [] };
  }

  for (const item of skills) {
    if (typeof item !== "string" || !item.trim()) {
      return { isValid: false, error: "Skills cannot be blank.", skills: [] };
    }
    if (item.trim().length > MAX_RESUME_SKILL_LENGTH) {
      return {
        isValid: false,
        error: `Each skill must be ${MAX_RESUME_SKILL_LENGTH} characters or fewer.`,
        skills: [],
      };
    }
  }

  const normalized = normalizeRequiredSkills(skills);
  if (normalized.length > MAX_RESUME_SKILLS) {
    return {
      isValid: false,
      error: `A maximum of ${MAX_RESUME_SKILLS} skills can be saved.`,
      skills: [],
    };
  }

  return { isValid: true, error: "", skills: normalized };
}

export function getResumeActionPermissions(resume, orgContext) {
  if (!resume || typeof resume !== "object") {
    return {
      canViewDetails: false,
      canViewText: false,
      canEditSkills: false,
      canReparse: false,
      canDelete: false,
    };
  }

  const writable = canWriteJobs(orgContext);
  const isDone = resume.status === "done";
  const parsed = parseResumeDataSafe(resume.parsed_data);

  return {
    canViewDetails: true,
    canViewText: isDone,
    canEditSkills: writable && isDone && parsed.hasParsedObject,
    canReparse: writable && isDone,
    canDelete: writable,
  };
}

export function shouldMarkScoringStaleAfterBatchUpload(batchOut) {
  if (!batchOut || typeof batchOut !== "object") return false;
  const accepted =
    (Number(batchOut.queued) || 0)
    + (Number(batchOut.processing) || 0)
    + (Number(batchOut.done) || 0);
  return accepted > 0;
}

export function formatResumeExperience(years) {
  if (typeof years !== "number" || !Number.isFinite(years) || years < 0) {
    return "Not extracted";
  }
  const formatted = Number.isInteger(years) ? String(years) : String(Number(years.toFixed(1)));
  return formatted === "1" ? "1 year" : `${formatted} years`;
}

export function formatResumeEducation(level, inProgress) {
  const hasLevel = typeof level === "string" && level.trim().length > 0;
  const hasInProgress = typeof inProgress === "string" && inProgress.trim().length > 0;

  if (!hasLevel && !hasInProgress) {
    return "Not extracted";
  }
  if (hasLevel && hasInProgress) {
    return `${formatJobEducationLabel(level)} (${formatJobEducationLabel(inProgress)} in progress)`;
  }
  if (hasLevel) {
    return formatJobEducationLabel(level);
  }
  return `${formatJobEducationLabel(inProgress)} (in progress)`;
}
