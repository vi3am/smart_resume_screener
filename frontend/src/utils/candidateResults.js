export function filterScoredCandidates(results, query, minimumScore) {
  const normalizedQuery = query.trim().toLocaleLowerCase();
  const scoreFloor = Number(minimumScore) || 0;

  return results.filter((result) => {
    if (Number(result.overall_score) < scoreFloor) return false;
    if (!normalizedQuery) return true;
    const searchableText = [
      result.candidate_name,
      result.filename,
      ...(result.matched_skills || []),
      ...(result.missing_skills || []),
    ].filter(Boolean).join(" ").toLocaleLowerCase();
    return searchableText.includes(normalizedQuery);
  });
}
