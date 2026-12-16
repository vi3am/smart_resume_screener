/**
 * Browser-side CSV shortlist exporter using verified ScoredResumeOut fields.
 *
 * Includes RFC 4180 quoting/escaping and spreadsheet formula-injection
 * neutralization for leading =, +, -, or @ characters (including after
 * leading whitespace/control characters).
 */

const FORMULA_PREFIX_PATTERN = /^[\t\r\n ]*[=+\-@]/;

export const ADVISORY_DISCLAIMER_TEXT =
  "Advisory hybrid_v2 match score for recruiter triage only; does not establish candidate ability, job performance, fairness, or real-world hiring accuracy.";

export const SHORTLIST_CSV_HEADERS = [
  "Rank",
  "Resume ID",
  "Candidate",
  "Filename",
  "Overall score",
  "Skills score",
  "Experience score",
  "Education score",
  "Semantic score",
  "Matched skills",
  "Missing skills",
  "Relevant experience years",
  "Total experience years",
  "Required experience years",
  "Education level",
  "Education in progress",
  "Required education level",
  "Stage",
  "Notes",
  "Advisory disclaimer",
];

export function sanitizeCsvCell(value) {
  let text = value === null || value === undefined ? "" : String(value);
  if (FORMULA_PREFIX_PATTERN.test(text)) {
    text = `'${text}`;
  }
  return `"${text.replaceAll('"', '""')}"`;
}

export function buildShortlistCsv(selectedResults, { decisionsByResumeId } = {}) {
  if (!Array.isArray(selectedResults) || selectedResults.length === 0) {
    return "";
  }

  const rows = selectedResults.map((result) => {
    const decision = decisionsByResumeId instanceof Map
      ? decisionsByResumeId.get(result.resume_id)
      : null;
    return [
      result.rank,
      result.resume_id,
      result.candidate_name ?? "",
      result.filename ?? "",
      result.overall_score,
      result.skills_score,
      result.experience_score,
      result.education_score,
      result.semantic_score,
      Array.isArray(result.matched_skills) ? result.matched_skills.join("; ") : "",
      Array.isArray(result.missing_skills) ? result.missing_skills.join("; ") : "",
      result.experience_years ?? "",
      result.total_experience_years ?? "",
      result.required_experience_years ?? "",
      result.education_level ?? "",
      result.education_in_progress ?? "",
      result.required_education_level ?? "",
      decision?.stage ?? "unreviewed",
      decision?.notes ?? "",
      ADVISORY_DISCLAIMER_TEXT,
    ];
  });

  return [SHORTLIST_CSV_HEADERS, ...rows]
    .map((row) => row.map(sanitizeCsvCell).join(","))
    .join("\r\n");
}

function formatIsoDate(dateInput) {
  const date = dateInput instanceof Date && !Number.isNaN(dateInput.getTime())
    ? dateInput
    : new Date();
  return date.toISOString().slice(0, 10);
}

function slugifyTitle(title) {
  if (typeof title !== "string" || !title.trim()) return "";
  return title
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 48);
}

export function buildShortlistCsvFilename({ jobId, jobTitle = "", date = new Date() } = {}) {
  const safeId = jobId !== null && jobId !== undefined && String(jobId).trim()
    ? `job-${String(jobId).trim()}`
    : "job";
  const slug = slugifyTitle(jobTitle);
  const dateStamp = formatIsoDate(date);
  return slug
    ? `shortlist-${safeId}-${slug}-${dateStamp}.csv`
    : `shortlist-${safeId}-${dateStamp}.csv`;
}

export function downloadShortlistCsv(
  selectedResults,
  { jobId, jobTitle, decisionsByResumeId } = {},
) {
  const csv = buildShortlistCsv(selectedResults, { decisionsByResumeId });
  if (!csv) return false;

  const blob = new Blob([`\uFEFF${csv}`], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = buildShortlistCsvFilename({ jobId, jobTitle });
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  return true;
}
