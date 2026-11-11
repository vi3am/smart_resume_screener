export function hasUnscoredResumes(run, completedResumeCount) {
  return Boolean(run && completedResumeCount > (run.results?.length ?? 0));
}

export function getStaleRunNotice(detail) {
  if (typeof detail !== "string" || detail === "No scoring run yet for this job") {
    return "";
  }
  if (
    detail === "Job requirements changed. Run scoring again."
    || detail === "Resume skills or content changed. Run scoring again."
    || detail === "Resume list changed. Run scoring again."
  ) {
    return "Job or candidate data changed. Run scoring again to refresh the ranking.";
  }
  return "";
}
