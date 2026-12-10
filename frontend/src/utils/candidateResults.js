export function filterScoredCandidates(results, query, minimumScore) {
  if (!Array.isArray(results)) return [];
  const normalizedQuery = typeof query === "string" ? query.trim().toLocaleLowerCase() : "";
  const hasMinScore =
    minimumScore !== null
    && minimumScore !== undefined
    && String(minimumScore).trim() !== ""
    && Number.isFinite(Number(minimumScore));
  const scoreFloor = hasMinScore ? Number(minimumScore) : null;

  return results.filter((result) => {
    if (scoreFloor !== null) {
      const rawScore = Number(result?.overall_score);
      if (!Number.isFinite(rawScore) || rawScore < scoreFloor) return false;
    }
    if (!normalizedQuery) return true;
    const searchableText = [
      result?.candidate_name,
      result?.filename,
      ...(Array.isArray(result?.matched_skills) ? result.matched_skills : []),
    ]
      .filter(Boolean)
      .join(" ")
      .toLocaleLowerCase();
    return searchableText.includes(normalizedQuery);
  });
}
