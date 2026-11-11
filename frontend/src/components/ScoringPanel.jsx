import { Fragment, useEffect, useState } from "react";
import client from "../api/client";
import { getErrorMessage } from "../api/errorMessage";
import { filterScoredCandidates, shortlistToCsv } from "../utils/candidateResults";
import { formatEducationLabel, getStaleRunNotice, hasUnscoredResumes } from "../utils/scoringRun";
import { clearScoringStale, isScoringStale } from "../utils/scoringState";

function ScoreBar({ label, value }) {
  const score = Number(value) || 0;
  const width = Math.min(100, Math.max(0, score));

  return (
    <div className="score-cell">
      <div className="score-label">
        <span>{label}</span>
        <span>{score.toFixed(1)}</span>
      </div>
      <div className="score-track">
        <div style={{ width: `${width}%` }} />
      </div>
    </div>
  );
}

function SkillChips({ skills, matched }) {
  if (!skills?.length) return <span className="none-label">None</span>;

  return (
    <div className="result-skills">
      {skills.map((skill) => (
        <span
          key={skill}
          className={matched ? "result-skill matched" : "result-skill missing"}
        >
          {skill}
        </span>
      ))}
    </div>
  );
}

const componentLabels = {
  skills: "Required skills",
  experience: "Minimum experience",
  education: "Education",
  semantic: "Semantic similarity",
};

export default function ScoringPanel({
  jobId,
  uploadVersion,
  completedResumeCount,
  canRunScoring = true,
}) {
  const [run, setRun] = useState(null);
  const [loadingRun, setLoadingRun] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");
  const [runNotice, setRunNotice] = useState("");
  const [scoringStale, setScoringStale] = useState(() => isScoringStale(jobId));
  const [scoredUploadVersion, setScoredUploadVersion] = useState(uploadVersion);
  const [search, setSearch] = useState("");
  const [minimumScore, setMinimumScore] = useState("0");
  const [selectedResumeIds, setSelectedResumeIds] = useState(() => new Set());
  const [expandedResumeIds, setExpandedResumeIds] = useState(() => new Set());
  const stale = scoringStale || uploadVersion > scoredUploadVersion || hasUnscoredResumes(run, completedResumeCount);

  useEffect(() => {
    let active = true;
    client.get(`/jobs/${jobId}/scoring-runs/latest`)
      .then(({ data }) => {
        if (active) setRun(data);
      })
      .catch((requestError) => {
        if (!active) return;
        if (requestError.response?.status === 404) {
          setRun(null);
          const detail = requestError.response.data?.detail;
          setRunNotice(getStaleRunNotice(detail));
          return;
        }
        setError(getErrorMessage(requestError, "Could not load the latest scoring run."));
      })
      .finally(() => {
        if (active) setLoadingRun(false);
      });

    return () => { active = false; };
  }, [jobId]);

  const runScoring = async () => {
    setError("");
    setRunNotice("");
    setRunning(true);
    try {
      const { data } = await client.post(`/jobs/${jobId}/scoring-runs/`, undefined, { timeout: 120000 });
      setRun(data);
      setScoredUploadVersion(uploadVersion);
      clearScoringStale(jobId);
      setScoringStale(false);
    } catch (requestError) {
      setError(getErrorMessage(requestError, "Could not run scoring."));
    } finally {
      setRunning(false);
    }
  };

  const visibleResults = filterScoredCandidates(run?.results || [], search, minimumScore);
  const formula = Object.entries(run?.weights || {}).map(([name, weight]) => (
    `${(Number(weight) * 100).toFixed(0)}% ${componentLabels[name] || name.toLowerCase()}`
  ));
  const shortlist = (run?.results || []).filter((result) => selectedResumeIds.has(result.resume_id));

  const toggleShortlist = (resumeId, checked) => {
    setSelectedResumeIds((current) => {
      const next = new Set(current);
      if (checked) next.add(resumeId);
      else next.delete(resumeId);
      return next;
    });
  };

  const toggleDetails = (resumeId) => {
    setExpandedResumeIds((current) => {
      const next = new Set(current);
      if (next.has(resumeId)) next.delete(resumeId);
      else next.add(resumeId);
      return next;
    });
  };

  const exportShortlist = () => {
    const blob = new Blob(["\uFEFF", shortlistToCsv(shortlist)], {
      type: "text/csv;charset=utf-8",
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `job-${jobId}-shortlist.csv`;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  return (
    <section className="panel scoring-panel" id="scoring-results">
      <div className="scoring-heading">
        <div>
          <p className="eyebrow">MATCH ANALYSIS</p><h2>Scoring results</h2>
          <p>{canRunScoring ? "Compare each processed resume against this role." : "You can review and export results; a recruiter must run scoring."} Match scores support shortlisting only; they are not conclusions about overall ability or substitutes for the recruiter’s final decision.</p>
        </div>
        {canRunScoring && <button
          type="button"
          onClick={runScoring}
          disabled={loadingRun || running}
          className="button button-primary"
        >
          {running ? "Scoring..." : run ? "Re-run scoring" : "Run scoring"}
        </button>}
      </div>

      {loadingRun && <p className="scoring-message" role="status">Loading the latest scoring run…</p>}
      {running && (
        <p className="scoring-message" role="status">
          Scoring resumes now. The first run may take up to a minute while the model loads.
        </p>
      )}
      {error && <p className="alert alert-error" role="alert">{error}</p>}
      {runNotice && <p className="alert alert-warning" role="status">{runNotice}</p>}
      {stale && (
        <p className="alert alert-warning" role="status">
          Candidate data changed. {canRunScoring ? "Run scoring again to refresh the ranking." : "Ask a recruiter to refresh the ranking."}
        </p>
      )}

      {!loadingRun && !error && !run && (
        <p className="scoring-empty">
          No scoring run yet. Upload a resume, then run scoring to create a ranking.
        </p>
      )}

      {run && (
        <div className="scoring-content">
          <dl className="run-metadata">
            <div><dt>Run ID</dt><dd>{run.id}</dd></div>
            <div><dt>Created</dt><dd>{new Date(run.created_at).toLocaleString()}</dd></div>
            <div>
              <dt>Weights used</dt>
              <dd className="run-weights">
                {Object.entries(run.weights || {}).map(([name, value]) => (
                  <span key={name}>
                    {componentLabels[name] || name}
                    : {(Number(value) * 100).toFixed(0)}%
                  </span>
                ))}
              </dd>
            </div>
          </dl>
          <div className="scoring-formula" aria-label="Scoring formula">
            <strong>How the score is calculated</strong>
            <p>
              Overall = {formula.join(" + ")}. Each component is scored from 0 to 100;
              the run records the weights used.
            </p>
            <p>
              Required skills are the explicit must-haves listed for the job. Preferred
              skills are not a separate structured field or scored component in this
              version; wording in the job description can affect semantic similarity.
              Experience compares extracted years with the job minimum, and education
              compares the detected level with the job requirement.
            </p>
          </div>

          {run.results.length === 0 ? (
            <p className="scoring-empty">This run has no candidate results.</p>
          ) : (
            <>
              <div className="candidate-filters">
                <label>
                  Search candidates
                  <input
                    type="search"
                    value={search}
                    onChange={(event) => setSearch(event.target.value)}
                    placeholder="Name, filename, or skill"
                  />
                </label>
                <label>
                  Minimum match score
                  <select value={minimumScore} onChange={(event) => setMinimumScore(event.target.value)}>
                    <option value="0">Any score</option>
                    <option value="50">50 and above</option>
                    <option value="75">75 and above</option>
                  </select>
                </label>
                <div className="shortlist-actions">
                  <span>{shortlist.length} shortlisted</span>
                  <button
                    type="button"
                    className="button button-secondary"
                    onClick={exportShortlist}
                    disabled={shortlist.length === 0}
                  >
                    Export shortlist CSV
                  </button>
                </div>
              </div>
              {visibleResults.length === 0 ? (
                <p className="scoring-empty">No candidates match these filters.</p>
              ) : (
                <div className="results-table-wrap">
                  <table className="results-table">
                    <thead>
                      <tr>
                        <th scope="col">Shortlist</th>
                        <th scope="col">Rank</th>
                        <th scope="col">Candidate</th>
                        <th scope="col">Match score</th>
                        <th scope="col">Review</th>
                      </tr>
                    </thead>
                    <tbody>
                      {visibleResults.map((result) => {
                        const expanded = expandedResumeIds.has(result.resume_id);
                        const score = Number(result.overall_score) || 0;
                        const weightedParts = [
                          ["skills", result.skills_score],
                          ["experience", result.experience_score],
                          ["education", result.education_score],
                          ["semantic", result.semantic_score],
                        ];
                        const calculation = weightedParts.map(([name, value]) => (
                          `${(Number(run.weights?.[name] || 0) * 100).toFixed(0)}% × ${Number(value).toFixed(2)}`
                        ));
                        const requiredExperience = Number.isFinite(result.required_experience_years)
                          ? `${result.required_experience_years} required`
                          : "the requirement was not provided by the API";
                        const experienceEvidence = result.experience_years == null
                          ? `No experience duration was extracted; the score uses 0 years against ${requiredExperience}.`
                          : `${result.experience_years} extracted years against ${requiredExperience}.`;
                        const educationEvidence = [
                          result.education_level && `Completed: ${formatEducationLabel(result.education_level)}`,
                          result.education_in_progress && `In progress: ${formatEducationLabel(result.education_in_progress)}`,
                        ].filter(Boolean).join("; ") || "No education level was extracted.";
                        return (
                          <Fragment key={result.resume_id}>
                            <tr className={expanded ? "result-row is-expanded" : "result-row"}>
                              <td>
                                <input
                                  type="checkbox"
                                  aria-label={`Add ${result.candidate_name || result.filename} to shortlist`}
                                  checked={selectedResumeIds.has(result.resume_id)}
                                  onChange={(event) => toggleShortlist(result.resume_id, event.target.checked)}
                                />
                              </td>
                              <td><span className="rank-number">{String(result.rank).padStart(2, "0")}</span></td>
                              <td className="result-candidate">
                                <div>{result.candidate_name || "Name not detected"}</div>
                                <span>{result.filename}</span>
                              </td>
                              <td>
                                <div className="match-score-cell">
                                  <strong className="overall-score">{score.toFixed(1)}<small>/100</small></strong>
                                  <span className={`match-quality${score >= 75 ? " quality-strong" : score >= 50 ? " quality-review" : " quality-low"}`}>
                                    {score >= 75 ? "Higher match" : score >= 50 ? "Review" : "Lower match"}
                                  </span>
                                </div>
                              </td>
                              <td>
                                <button
                                  type="button"
                                  className="details-toggle"
                                  aria-expanded={expanded}
                                  onClick={() => toggleDetails(result.resume_id)}
                                >
                                  {expanded ? "Hide breakdown" : "View breakdown"}
                                  <span aria-hidden="true">{expanded ? "−" : "+"}</span>
                                </button>
                              </td>
                            </tr>
                            {expanded && (
                              <tr className="result-detail-row">
                                <td colSpan="5">
                                  <div className="result-detail-panel">
                                    <div className="result-component-grid">
                                      <ScoreBar label={`Required skills · ${(Number(run.weights?.skills || 0) * 100).toFixed(0)}%`} value={result.skills_score} />
                                      <ScoreBar label={`Minimum experience · ${(Number(run.weights?.experience || 0) * 100).toFixed(0)}%`} value={result.experience_score} />
                                      <ScoreBar label={`Education · ${(Number(run.weights?.education || 0) * 100).toFixed(0)}%`} value={result.education_score} />
                                      <ScoreBar label={`Semantic similarity · ${(Number(run.weights?.semantic || 0) * 100).toFixed(0)}%`} value={result.semantic_score} />
                                    </div>
                                    <div className="result-skill-columns">
                                      <div><strong>Matched required skills</strong><SkillChips skills={result.matched_skills} matched /></div>
                                      <div><strong>Missing required skills</strong><SkillChips skills={result.missing_skills} matched={false} /></div>
                                    </div>
                                    <div className="result-score-explanation">
                                      <p><strong>Required skills:</strong> the score is the percentage of unique required skills matched by normalized skill names and aliases. With no required skills, this component defaults to 100%.</p>
                                      <p><strong>Experience:</strong> {experienceEvidence} A zero requirement receives 100%; otherwise the score is capped at 100% of the requirement.</p>
                                      <p><strong>Education:</strong> {educationEvidence} Requirement: {formatEducationLabel(result.required_education_level)}. A completed level at or above the requirement scores 100%; an in-progress requirement receives at least 70%; lower levels scale by education level.</p>
                                      <p><strong>Semantic similarity:</strong> the average of the best available three resume section chunks is compared with the job text and mapped from cosine similarity 0.05–0.60 onto 0–100. Long text is split at the model token limit. It measures text similarity, not competence.</p>
                                      <p><strong>Overall calculation:</strong> {calculation.join(" + ")} = {score.toFixed(2)} / 100.</p>
                                    </div>
                                  </div>
                                </td>
                              </tr>
                            )}
                          </Fragment>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
        </div>
      )}
    </section>
  );
}
