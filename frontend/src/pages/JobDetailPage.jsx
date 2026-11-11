import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import AppShell from "../components/AppShell";
import ResumeBatchProgress from "../components/ResumeBatchProgress";
import client from "../api/client";
import { getErrorMessage } from "../api/errorMessage";
import {
  MAX_RESUME_BATCH_BYTES,
  MAX_RESUME_FILE_BYTES,
  MAX_RESUME_UPLOAD_FILES,
} from "../utils/uploadLimits";
import { markScoringStale } from "../utils/scoringState";
import { useOrganization } from "../context/OrganizationContext";

const educationLabel = (value) => ({ high_school: "High school", associate: "Associate", bachelor: "Bachelor’s", master: "Master’s", phd: "PhD" }[value] || value || "Not detected");
const jobFormValues = (value) => ({
  title: value.title,
  description: value.description,
  required_skills: value.required_skills || [],
  min_years_experience: value.min_years_experience,
  min_education_level: value.min_education_level,
});

const educationSummary = (parsed) => {
  const completed = educationLabel(parsed.education_level);
  const inProgress = parsed.education_in_progress;
  if (!inProgress) return completed;
  const progressLabel = `${educationLabel(inProgress)} in progress`;
  return parsed.education_level ? `${completed} · ${progressLabel}` : progressLabel;
};

function ResumeCard({
  resume,
  canWrite,
  savingSkills,
  actionsDisabled,
  onSaveSkills,
  resumeText,
  loadingResumeText,
  onViewResumeText,
}) {
  const parsed = resume.parsed_data || {};
  const parsedSkills = Array.isArray(parsed.skills) ? parsed.skills : [];
  const skillsText = parsedSkills.join("\n");
  const [editingSkills, setEditingSkills] = useState(false);
  const [skillsDraft, setSkillsDraft] = useState("");
  const [showResumeText, setShowResumeText] = useState(false);

  const saveSkills = async () => {
    const saved = await onSaveSkills(
      resume,
      skillsDraft.split("\n").map((skill) => skill.trim()).filter(Boolean),
    );
    if (saved) setEditingSkills(false);
  };

  return (
    <article className="candidate-card">
      <div className="candidate-avatar">{(parsed.name || resume.filename || "?").slice(0, 1).toUpperCase()}</div>
      <div className="candidate-main">
        <div className="candidate-heading"><div><h3>{parsed.name || "Name not detected"}</h3><p>{resume.filename}</p></div></div>
        <div className="candidate-contact">
          <span>{parsed.email ? `✉ ${parsed.email}` : "Email not detected"}</span>
          <span>{parsed.phone ? `⌕ ${parsed.phone}` : "Phone not detected"}</span>
        </div>
        <div className="candidate-facts"><span>{parsed.years_experience != null ? `${parsed.years_experience} yrs experience` : "Experience not detected"}</span><span>{educationSummary(parsed)}</span></div>
        {resume.status === "done" && (
          <div className="resume-text-review">
            <button
              type="button"
              className="button button-secondary button-small"
              onClick={async () => {
                if (resumeText) {
                  setShowResumeText((visible) => !visible);
                  return;
                }
                if (await onViewResumeText(resume)) setShowResumeText(true);
              }}
              disabled={loadingResumeText}
              aria-expanded={Boolean(resumeText && showResumeText)}
            >
              {loadingResumeText
                ? "Loading resume text…"
                : showResumeText ? "Hide extracted CV text" : "View extracted CV text"}
            </button>
            <p className="candidate-contact">The uploaded original is deleted after processing; this is the text extracted from it.</p>
            {resumeText && showResumeText && (
              <pre className="resume-extracted-text" aria-label={`Extracted text from ${resume.filename}`}>{resumeText}</pre>
            )}
          </div>
        )}
        <div className="resume-skill-review">
          <div className="resume-skill-heading">
            <strong>Extracted skills</strong>
            {parsed.skills_reviewed && <span className="skill-review-status">Recruiter reviewed</span>}
          </div>
          {parsedSkills.length > 0
            ? <div className="skill-list">{parsedSkills.slice(0, 6).map((skill) => <span className="skill-chip" key={skill}>{skill}</span>)}{parsedSkills.length > 6 && <span className="skill-more">+{parsedSkills.length - 6}</span>}</div>
            : <p className="candidate-contact">{parsed.skills_reviewed ? "No skills listed after review" : "No skills detected"}</p>}
          {canWrite && resume.status === "done" && (
            editingSkills
              ? <div className="resume-skill-editor">
                <label className="field-label">One skill per line
                  <textarea rows={4} maxLength={4096} value={skillsDraft} onChange={(event) => setSkillsDraft(event.target.value)} />
                </label>
                <div className="resume-skill-edit-actions">
                  <button type="button" className="button button-secondary button-small" onClick={() => { setSkillsDraft(skillsText); setEditingSkills(false); }} disabled={actionsDisabled}>Cancel</button>
                  <button type="button" className="button button-primary button-small" onClick={saveSkills} disabled={actionsDisabled}>{savingSkills ? "Saving…" : "Save skills"}</button>
                </div>
              </div>
              : <button type="button" className="button button-secondary button-small" onClick={() => { setSkillsDraft(skillsText); setEditingSkills(true); }} disabled={actionsDisabled}>Review/edit skills</button>
          )}
        </div>
        {resume.failure_reason && <p className="candidate-failure">{resume.failure_reason}</p>}
      </div>
      <span className={`status-pill status-${resume.status}`}>{resume.status === "done" ? "Ready" : resume.status === "failed" ? "Needs attention" : "Processing"}</span>
    </article>
  );
}

export default function JobDetailPage() {
  const { jobId } = useParams();
  return <JobDetailContent key={jobId} jobId={jobId} />;
}

function JobDetailContent({ jobId }) {
  const { activeOrganization } = useOrganization();
  const canWrite = ["owner", "admin", "recruiter"].includes(activeOrganization?.role);
  const canDeleteJob = ["owner", "admin"].includes(activeOrganization?.role);
  const fileInput = useRef(null);
  const [job, setJob] = useState(null);
  const [resumes, setResumes] = useState([]);
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [selectedFiles, setSelectedFiles] = useState([]);
  const [uploadProgress, setUploadProgress] = useState("");
  const [uploadBatches, setUploadBatches] = useState([]);
  const [batchHistoryError, setBatchHistoryError] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [editingJob, setEditingJob] = useState(false);
  const [savingJob, setSavingJob] = useState(false);
  const [jobForm, setJobForm] = useState(null);
  const [resumeActionId, setResumeActionId] = useState(null);
  const [resumeTextById, setResumeTextById] = useState({});
  const [loadingResumeTextId, setLoadingResumeTextId] = useState(null);
  const [deletingJob, setDeletingJob] = useState(false);
  const [archivingJob, setArchivingJob] = useState(false);
  const [candidateQuery, setCandidateQuery] = useState("");
  const [candidateStatus, setCandidateStatus] = useState("all");
  const navigate = useNavigate();

  useEffect(() => {
    let active = true;
    Promise.all([client.get(`/jobs/${jobId}`), client.get(`/jobs/${jobId}/resumes/`)])
      .then(([jobResponse, resumeResponse]) => {
        if (!active) return;
        setJob(jobResponse.data);
        setResumes(resumeResponse.data);
        setError("");
      })
      .catch((requestError) => {
        const detail = requestError.response?.data?.detail;
        if (active) setError(typeof detail === "string" ? detail : "Could not load this role.");
      })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [jobId]);

  useEffect(() => {
    let active = true;
    client.get(`/jobs/${jobId}/resumes/batches`)
      .then(({ data }) => {
        if (active) {
          setUploadBatches((current) => {
            const merged = [
              ...data,
              ...current.filter((batch) => !data.some((item) => item.batch_id === batch.batch_id)),
            ];
            return merged
              .sort((left, right) => Date.parse(right.created_at) - Date.parse(left.created_at))
              .slice(0, 10);
          });
          setBatchHistoryError("");
        }
      })
      .catch((requestError) => {
        if (active) {
          setBatchHistoryError(getErrorMessage(requestError, "Could not load previous resume batches."));
        }
      });
    return () => { active = false; };
  }, [jobId]);

  const addFiles = (event) => {
    const files = Array.from(event.target.files || []);
    if (files.length === 0) return;
    setError("");
    setNotice("");
    const accepted = [];
    const rejected = [];
    for (const file of files) {
      const extension = file.name.split(".").pop()?.toLowerCase();
      if (!["pdf", "docx"].includes(extension)) rejected.push(`${file.name}: choose a PDF or DOCX file.`);
      else if (file.size > MAX_RESUME_FILE_BYTES) rejected.push(`${file.name}: larger than the 5 MiB limit.`);
      else accepted.push({ file, selected: true });
    }
    const known = new Set(selectedFiles.map(({ file }) => `${file.name}:${file.size}:${file.lastModified}`));
    const additions = accepted.filter(({ file }) => {
      const key = `${file.name}:${file.size}:${file.lastModified}`;
      if (known.has(key)) return false;
      known.add(key);
      return true;
    });
    const remainingSlots = MAX_RESUME_UPLOAD_FILES - selectedFiles.length;
    if (additions.length > remainingSlots) {
      rejected.push(`Choose no more than ${MAX_RESUME_UPLOAD_FILES} files at a time.`);
    }
    let queuedBytes = selectedFiles.reduce((total, item) => total + item.file.size, 0);
    const additionsToQueue = [];
    for (const item of additions.slice(0, remainingSlots)) {
      if (queuedBytes + item.file.size > MAX_RESUME_BATCH_BYTES) {
        rejected.push(`${item.file.name}: adding it would exceed the 100 MiB batch limit.`);
        continue;
      }
      queuedBytes += item.file.size;
      additionsToQueue.push(item);
    }
    if (additionsToQueue.length) {
      setSelectedFiles((current) => [...current, ...additionsToQueue]);
    }
    setError(rejected.join(" "));
    event.target.value = "";
  };

  const uploadSelected = async () => {
    const filesToUpload = selectedFiles.filter(({ selected }) => selected).map(({ file }) => file);
    if (filesToUpload.length === 0) return;
    setError("");
    setNotice("");
    setUploading(true);
    setUploadProgress(`Uploading ${filesToUpload.length} file${filesToUpload.length === 1 ? "" : "s"}…`);
    const body = new FormData();
    filesToUpload.forEach((file) => body.append("files", file));
    try {
      const response = await client.post(`/jobs/${jobId}/resumes/batch`, body);
      const batch = response.data;
      setUploadBatches((current) => [batch, ...current.filter((item) => item.batch_id !== batch.batch_id)].slice(0, 10));
      setSelectedFiles((current) => current.filter(({ file }) => !filesToUpload.includes(file)));
      if (batch.queued + batch.processing + batch.done > 0) {
        markScoringStale(jobId);
        setNotice(`${filesToUpload.length} file${filesToUpload.length === 1 ? " was" : "s were"} accepted for processing. The ranking will need to be refreshed.`);
      }
      try {
        const resumeResponse = await client.get(`/jobs/${jobId}/resumes/`);
        setResumes(resumeResponse.data);
      } catch {
        setError("Uploads were accepted, but the resume list could not be refreshed.");
      }
    } catch (requestError) {
      const detail = requestError.response?.data?.detail;
      setError(typeof detail === "string" ? detail : "Could not upload the selected resumes.");
    } finally {
      setUploading(false);
      setUploadProgress("");
    }
  };

  const toggleFile = (file, selected) => setSelectedFiles((current) => current.map((item) => item.file === file ? { ...item, selected } : item));
  const allFilesSelected = selectedFiles.length > 0 && selectedFiles.every(({ selected }) => selected);

  const saveJob = async (event) => {
    event.preventDefault();
    setError("");
    setNotice("");
    setSavingJob(true);
    try {
      const { data } = await client.put(`/jobs/${jobId}`, {
        ...jobForm,
        title: jobForm.title.trim(),
        description: jobForm.description.trim(),
        required_skills: jobForm.required_skills.split(",").map((skill) => skill.trim()).filter(Boolean),
        min_years_experience: Number(jobForm.min_years_experience),
      });
      setJob(data);
      setEditingJob(false);
      markScoringStale(jobId);
      setNotice("Job requirements updated. Run scoring again to refresh the ranking.");
    } catch (requestError) {
      setError(getErrorMessage(requestError, "Could not update this role."));
    } finally {
      setSavingJob(false);
    }
  };

  const reparseResume = async (resume) => {
    if (!window.confirm(`Reparse ${resume.filename}? The current ranking will need to be refreshed.`)) return;
    setError("");
    setNotice("");
    setResumeActionId(resume.id);
    try {
      const { data: reparsed } = await client.post(`/jobs/${jobId}/resumes/${resume.id}/reparse`);
      setResumes((current) => current.map((item) => item.id === resume.id ? reparsed : item));
      markScoringStale(jobId);
      setNotice(`${resume.filename} was reparsed. Run scoring again to refresh the ranking.`);
    } catch (requestError) {
      setError(getErrorMessage(requestError, `Could not reparse ${resume.filename}.`));
    } finally {
      setResumeActionId(null);
    }
  };

  const saveResumeSkills = async (resume, skills) => {
    setError("");
    setNotice("");
    setResumeActionId(resume.id);
    try {
      const { data: updated } = await client.put(`/jobs/${jobId}/resumes/${resume.id}/skills`, { skills });
      setResumes((current) => current.map((item) => item.id === resume.id ? updated : item));
      markScoringStale(jobId);
      setNotice(`Skills for ${resume.filename} were saved. Run scoring again to refresh the ranking.`);
      return true;
    } catch (requestError) {
      setError(getErrorMessage(requestError, `Could not save skills for ${resume.filename}.`));
      return false;
    } finally {
      setResumeActionId(null);
    }
  };

  const viewResumeText = async (resume) => {
    setError("");
    setLoadingResumeTextId(resume.id);
    try {
      const { data } = await client.get(`/jobs/${jobId}/resumes/${resume.id}/text`);
      setResumeTextById((current) => ({ ...current, [resume.id]: data.text }));
      return true;
    } catch (requestError) {
      setError(getErrorMessage(requestError, `Could not load extracted text for ${resume.filename}.`));
      return false;
    } finally {
      setLoadingResumeTextId(null);
    }
  };

  const deleteResume = async (resume) => {
    if (!window.confirm(`Permanently delete ${resume.filename} and its extracted data?`)) return;
    setError("");
    setNotice("");
    setResumeActionId(resume.id);
    try {
      await client.delete(`/jobs/${jobId}/resumes/${resume.id}`);
      setResumes((current) => current.filter((item) => item.id !== resume.id));
      markScoringStale(jobId);
      setNotice(`${resume.filename} and its extracted data were deleted.`);
    } catch (requestError) {
      setError(getErrorMessage(requestError, `Could not delete ${resume.filename}.`));
    } finally {
      setResumeActionId(null);
    }
  };

  const deleteJob = async () => {
    if (!window.confirm(`Delete the job "${job.title}"? This action cannot be undone.`)) return;
    setError("");
    setDeletingJob(true);
    try {
      await client.delete(`/jobs/${jobId}`);
      localStorage.removeItem(`scoring-stale:${jobId}`);
      navigate("/", { replace: true });
    } catch (requestError) {
      setError(getErrorMessage(requestError, "Could not delete this job. Delete its resumes first."));
    } finally {
      setDeletingJob(false);
    }
  };

  const toggleJobArchived = async () => {
    setError("");
    setNotice("");
    setArchivingJob(true);
    try {
      const { data: updatedJob } = await client.patch(`/jobs/${jobId}/archive`, {
        is_archived: !job.is_archived,
      });
      setJob(updatedJob);
      setNotice(updatedJob.is_archived ? "Role archived. It remains available in the Archived roles list." : "Role restored to Open roles.");
    } catch (requestError) {
      setError(getErrorMessage(requestError, "Could not update this role’s archive status."));
    } finally {
      setArchivingJob(false);
    }
  };

  if (loading) return <AppShell><div className="loading-card"><span className="spinner" />Loading role…</div></AppShell>;
  if (!job) return <AppShell><div className="empty-state compact"><h2>Role not found</h2><p>{error || "This job posting may have been removed."}</p><Link className="button button-secondary" to="/">Back to workspace</Link></div></AppShell>;

  const completed = resumes.filter((resume) => resume.status === "done").length;
  const failed = resumes.filter((resume) => resume.status === "failed").length;
  const visibleResumes = resumes.filter((resume) => {
    const parsed = resume.parsed_data || {};
    const query = candidateQuery.trim().toLowerCase();
    const searchable = [parsed.name, resume.filename, parsed.email, ...(parsed.skills || [])]
      .filter(Boolean)
      .join(" ")
      .toLowerCase();
    return (!query || searchable.includes(query))
      && (candidateStatus === "all" || resume.status === candidateStatus);
  });
  return (
    <AppShell>
      <div className="page-breadcrumb"><Link to="/">Workspace</Link><span>/</span><span>{job.title}</span></div>
      <section className="job-hero">
        <div className="job-hero-content"><div className="job-title-line"><span className="role-icon large">{job.title.slice(0, 1).toUpperCase()}</span><div><p className="eyebrow">ROLE WORKSPACE <span className={job.is_archived ? "archived-dot" : "green-dot"} /> {job.is_archived ? "ARCHIVED" : "OPEN"}</p><h1>{job.title}</h1></div>{canWrite && <button type="button" className="button button-secondary job-archive-button" onClick={toggleJobArchived} disabled={archivingJob}>{archivingJob ? "Saving…" : job.is_archived ? "Unarchive role" : "Archive role"}</button>}{canWrite && <button
          type="button"
          className="button button-secondary job-edit-button"
          onClick={() => {
            setJobForm({ ...jobFormValues(job), required_skills: (job.required_skills || []).join(", ") });
            setEditingJob(true);
          }}
        >
          Edit role
        </button>}</div><p className="job-description">{job.description}</p><div className="job-requirements"><span>◷ {job.min_years_experience}+ years</span><span>⌂ {educationLabel(job.min_education_level)}</span>{job.required_skills?.length > 0 && <span>✳ {job.required_skills.length} required skills</span>}</div>{job.required_skills?.length > 0 && <div className="skill-list job-skills">{job.required_skills.map((skill) => <span className="skill-chip" key={skill}>{skill}</span>)}</div>}</div>
        <div className="job-stats"><div><strong>{resumes.length}</strong><span>Total resumes</span></div><div><strong>{completed}</strong><span>Ready to review</span></div>{failed > 0 && <div className="job-stat-attention"><strong>{failed}</strong><span>Need attention</span></div>}</div>
      </section>

      <nav className="job-section-nav" aria-label="Role sections">
        <a href="#candidates" className="active">Candidates <span>{resumes.length}</span></a>
        <Link to={`/jobs/${jobId}/results`}>Scoring &amp; shortlist <span>→</span></Link>
      </nav>

      {editingJob && (
        <form className="panel job-form" onSubmit={saveJob}>
          <div className="panel-heading"><div><p className="eyebrow">EDIT ROLE</p><h2>Update job requirements</h2></div></div>
          <div className="form-grid">
            <label className="field-label field-span">Job title<input required maxLength={160} value={jobForm.title} onChange={(event) => setJobForm({ ...jobForm, title: event.target.value })} /></label>
            <label className="field-label field-span">Job description<textarea required rows={5} value={jobForm.description} onChange={(event) => setJobForm({ ...jobForm, description: event.target.value })} /></label>
            <label className="field-label field-span">Required skills <span className="optional">comma separated</span><input value={jobForm.required_skills} onChange={(event) => setJobForm({ ...jobForm, required_skills: event.target.value })} /></label>
            <label className="field-label">Minimum experience <span className="optional">years</span><input type="number" min="0" max="50" value={jobForm.min_years_experience} onChange={(event) => setJobForm({ ...jobForm, min_years_experience: event.target.value })} /></label>
            <label className="field-label">Minimum education<select value={jobForm.min_education_level} onChange={(event) => setJobForm({ ...jobForm, min_education_level: event.target.value })}><option value="high_school">High school</option><option value="associate">Associate</option><option value="bachelor">Bachelor’s</option><option value="master">Master’s</option><option value="phd">PhD</option></select></label>
          </div>
          <div className="form-actions"><button type="button" className="button button-secondary" onClick={() => setEditingJob(false)} disabled={savingJob}>Cancel</button><button type="submit" className="button button-primary" disabled={savingJob}>{savingJob ? "Saving…" : "Save role"}</button></div>
        </form>
      )}

      {error && <div className="alert alert-error" role="alert">{error}</div>}
      {notice && <div className="alert alert-success" role="status">{notice}<button className="alert-close" aria-label="Dismiss message" onClick={() => setNotice("")}>×</button></div>}

      <section className="candidate-section" id="candidates">
        <div className="section-heading candidate-section-heading"><div><p className="eyebrow">CANDIDATE PIPELINE</p><h2>Resumes</h2><p>{canWrite ? "Upload English text-based PDF or DOCX; scanned PDFs require optional OCR enabled on the worker. Up to 100 files per batch, 5 MiB each (100 MiB total)." : "You have read-only access to this candidate pipeline."}</p></div><div className="candidate-actions">{canWrite && <><input ref={fileInput} className="visually-hidden" type="file" multiple accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document" onChange={addFiles} disabled={uploading} /><button className="button button-secondary" onClick={() => fileInput.current?.click()} disabled={uploading}>＋ Choose resumes</button><button className="button button-primary" onClick={uploadSelected} disabled={uploading || !selectedFiles.some(({ selected }) => selected)}>{uploading ? <><span className="spinner small light-spinner" /> Uploading…</> : <>↑ Upload selected{selectedFiles.some(({ selected }) => selected) ? ` (${selectedFiles.filter(({ selected }) => selected).length})` : ""}</>}</button></>}<Link className="button button-secondary" to={`/jobs/${jobId}/results`}>View ranking <span aria-hidden="true">→</span></Link>{canDeleteJob && <button type="button" className="button button-danger" onClick={deleteJob} disabled={deletingJob}>{deletingJob ? "Deleting…" : "Delete role"}</button>}</div></div>
        {selectedFiles.length > 0 && <div className="upload-queue" aria-label="Files selected for upload"><div className="upload-queue-heading"><strong>{selectedFiles.length} file{selectedFiles.length === 1 ? "" : "s"} ready</strong><label><input type="checkbox" checked={allFilesSelected} onChange={(event) => setSelectedFiles((current) => current.map((item) => ({ ...item, selected: event.target.checked })))} disabled={uploading} /> Select all</label></div>{selectedFiles.map(({ file, selected }) => <label className="upload-file-row" key={`${file.name}:${file.size}:${file.lastModified}`}><input type="checkbox" checked={selected} onChange={(event) => toggleFile(file, event.target.checked)} disabled={uploading} /><span className="upload-file-name">{file.name}</span><span className="upload-file-size">{(file.size / (1024 * 1024)).toFixed(2)} MB</span></label>)}{uploadProgress && <p className="upload-progress" role="status">{uploadProgress}</p>}</div>}
        {uploadProgress && <p className="upload-progress" role="status">{uploadProgress}</p>}
        {batchHistoryError && <p className="alert alert-error" role="alert">{batchHistoryError}</p>}
        {uploadBatches.map((batch) => <ResumeBatchProgress
          key={batch.batch_id}
          jobId={jobId}
          initialBatch={batch}
          canRetry={canWrite}
          onComplete={async () => {
            markScoringStale(jobId);
            try {
              const { data } = await client.get(`/jobs/${jobId}/resumes/`);
              setResumes(data);
            } catch {
              setError("Resume processing finished, but the resume list could not be refreshed.");
            }
          }}
        />)}
        <div className="ranking-note"><span>ⓘ</span><span>This system supports shortlisting using consistent, predefined criteria; it does not make hiring decisions. You make the final decision. A match score compares available resume information with this role and is not a conclusion about the candidate’s overall ability. This system has not been evaluated for fairness.</span></div>
        {resumes.length === 0 ? <div className="empty-state resume-empty"><div className="upload-illustration">↑</div><h3>No resumes yet</h3><p>{canWrite ? "Add up to 100 English text-based PDF or DOCX files per batch, each no larger than 5 MiB. Scanned PDFs require optional OCR enabled on the worker." : "No resumes have been added to this role yet."}</p>{canWrite && <button className="button button-primary" onClick={() => fileInput.current?.click()}>Choose resumes <span aria-hidden="true">→</span></button>}</div> : (
          <>
          <div className="candidate-filters pipeline-filters">
            <label>Search candidates<input type="search" value={candidateQuery} onChange={(event) => setCandidateQuery(event.target.value)} placeholder="Name, filename, email, or skill" /></label>
            <label>Processing status<select value={candidateStatus} onChange={(event) => setCandidateStatus(event.target.value)}><option value="all">All statuses</option><option value="done">Ready to review</option><option value="processing">Processing</option><option value="queued">Queued</option><option value="failed">Needs attention</option></select></label>
            <span className="filter-result-count">Showing {visibleResumes.length} of {resumes.length}</span>
          </div>
          {visibleResumes.length === 0 ? <div className="empty-state filtered-empty"><h3>No candidates match these filters</h3><p>Try another search or choose a different processing status.</p></div> : <div className="candidate-list">{visibleResumes.map((resume) => (
            <div className="candidate-card-wrap" key={resume.id}>
              <ResumeCard
                resume={resume}
                canWrite={canWrite}
                savingSkills={resumeActionId === resume.id}
                actionsDisabled={resumeActionId !== null}
                onSaveSkills={saveResumeSkills}
                resumeText={resumeTextById[resume.id]}
                loadingResumeText={loadingResumeTextId === resume.id}
                onViewResumeText={viewResumeText}
              />
              <div className="candidate-card-actions">
                {canWrite && resume.status === "done" && (
                  <button
                    type="button"
                    className="button button-secondary button-small"
                    onClick={() => reparseResume(resume)}
                    disabled={resumeActionId !== null}
                  >
                    {resumeActionId === resume.id ? "Working…" : "Reparse"}
                  </button>
                )}
                {canWrite && <button
                  type="button"
                  className="button button-danger button-small"
                  onClick={() => deleteResume(resume)}
                  disabled={resumeActionId !== null}
                >
                  {resumeActionId === resume.id ? "Working…" : "Delete"}
                </button>}
              </div>
            </div>
          ))}</div>}
          </>
        )}
      </section>
    </AppShell>
  );
}
