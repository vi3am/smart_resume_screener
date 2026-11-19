import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import AppShell from "../components/AppShell";
import client from "../api/client";
import { useOrganization } from "../context/OrganizationContext";

const initialJob = { title: "", description: "", skills: "", min_years_experience: 0, min_education_level: "high_school" };

function JobForm({ onCancel, onCreated }) {
  const [form, setForm] = useState(initialJob);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const change = (event) => setForm({ ...form, [event.target.name]: event.target.value });

  const submit = async (event) => {
    event.preventDefault();
    setError("");
    setSaving(true);
    try {
      const response = await client.post("/jobs/", {
        title: form.title.trim(),
        description: form.description.trim(),
        required_skills: form.skills.split(",").map((skill) => skill.trim()).filter(Boolean),
        min_years_experience: Number(form.min_years_experience),
        min_education_level: form.min_education_level,
      });
      onCreated(response.data);
    } catch (requestError) {
      const detail = requestError.response?.data?.detail;
      setError(typeof detail === "string" ? detail : "Could not create this role. Try again.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <form className="panel job-form" onSubmit={submit}>
      <div className="panel-heading"><div><p className="eyebrow">NEW ROLE</p><h2>Set up a job posting</h2></div><button type="button" className="icon-button" aria-label="Close form" onClick={onCancel}>×</button></div>
      {error && <div className="alert alert-error" role="alert">{error}</div>}
      <div className="form-grid">
        <label className="field-label field-span">Job title<input name="title" value={form.title} onChange={change} placeholder="e.g. Product Designer" required maxLength={160} /></label>
        <label className="field-label field-span">Job description<textarea name="description" value={form.description} onChange={change} placeholder="What will this person work on? Include the experience and skills that matter." rows={5} required /></label>
        <label className="field-label field-span">Required skills <span className="optional">comma separated</span><input name="skills" value={form.skills} onChange={change} placeholder="Figma, research, prototyping" /></label>
        <label className="field-label">Minimum experience <span className="optional">years</span><input name="min_years_experience" type="number" min="0" max="50" value={form.min_years_experience} onChange={change} /></label>
        <label className="field-label">Minimum education<select name="min_education_level" value={form.min_education_level} onChange={change}><option value="high_school">High school</option><option value="associate">Associate</option><option value="bachelor">Bachelor’s</option><option value="master">Master’s</option><option value="phd">PhD</option></select></label>
      </div>
      <div className="form-actions"><button type="button" className="button button-secondary" onClick={onCancel}>Cancel</button><button className="button button-primary" type="submit" disabled={saving}>{saving ? "Creating…" : "Create role"}<span aria-hidden="true">→</span></button></div>
    </form>
  );
}

export default function DashboardPage() {
  const { activeOrganization, activeOrganizationId } = useOrganization();
  const canCreateJobs = ["owner", "admin", "recruiter"].includes(activeOrganization?.role);
  const [jobs, setJobs] = useState([]);
  const [pipelineCounts, setPipelineCounts] = useState({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [loadError, setLoadError] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [showArchived, setShowArchived] = useState(false);
  const [archivingJobId, setArchivingJobId] = useState(null);
  const navigate = useNavigate();

  useEffect(() => {
    let active = true;
    Promise.resolve()
      .then(() => {
        if (!active) return undefined;
        setLoading(true);
        setJobs([]);
        setPipelineCounts({});
        setError("");
        setLoadError("");
        setShowForm(false);
        if (!activeOrganizationId) return undefined;
        return client.get("/jobs/").then(async ({ data }) => {
          if (!active) return;
          setLoadError("");
          setJobs(data);
          const counts = await Promise.all(data.map(async (job) => {
            try {
              const { data: resumes } = await client.get(`/jobs/${job.id}/resumes/`);
              return [job.id, {
                total: resumes.length,
                ready: resumes.filter((resume) => resume.status === "done").length,
                failed: resumes.filter((resume) => resume.status === "failed").length,
              }];
            } catch {
              return [job.id, null];
            }
          }));
          if (active) setPipelineCounts(Object.fromEntries(counts));
        });
      })
      .catch((requestError) => {
        const detail = requestError.response?.data?.detail;
        if (active) {
          const message = typeof detail === "string" ? detail : "Could not load your roles.";
          setError(message);
          setLoadError(message);
        }
      })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [activeOrganizationId]);

  const addJob = (job) => {
    setJobs((current) => [job, ...current]);
    setPipelineCounts((current) => ({ ...current, [job.id]: { total: 0, ready: 0, failed: 0 } }));
    setShowForm(false);
    navigate(`/jobs/${job.id}`);
  };

  const toggleArchived = async (job) => {
    setError("");
    setArchivingJobId(job.id);
    try {
      const { data: updatedJob } = await client.patch(`/jobs/${job.id}/archive`, {
        is_archived: !job.is_archived,
      });
      setJobs((current) => current.map((item) => item.id === job.id ? updatedJob : item));
    } catch (requestError) {
      const detail = requestError.response?.data?.detail;
      setError(typeof detail === "string" ? detail : `Could not ${job.is_archived ? "restore" : "archive"} this role.`);
    } finally {
      setArchivingJobId(null);
    }
  };

  const visibleJobs = jobs.filter((job) => Boolean(job.is_archived) === showArchived);
  const activeJobs = jobs.filter((job) => !job.is_archived);
  const activePipeline = activeJobs.map((job) => pipelineCounts[job.id]).filter(Boolean);

  return (
    <AppShell>
      <section className="workspace-page-header">
        <div>
          <p className="eyebrow">RECRUITER WORKSPACE</p>
          <h1>Good work starts with a clear shortlist.</h1>
          <p className="page-lede">Manage roles, review resumes, and keep your hiring criteria in view.</p>
        </div>
        {canCreateJobs && (
          <button className="button button-primary create-button" onClick={() => setShowForm((shown) => !shown)}>
            <span className="button-plus" aria-hidden="true">＋</span>
            Create a role
          </button>
        )}
      </section>
      {!loading && jobs.length > 0 && (
        <section className="workspace-metrics" aria-label="Workspace overview">
          <article className="metric-card">
            <span className="metric-icon metric-icon-green" aria-hidden="true">▤</span>
            <div><span>Open roles</span><strong>{activeJobs.length}</strong></div>
          </article>
          <article className="metric-card">
            <span className="metric-icon metric-icon-blue" aria-hidden="true">▧</span>
            <div><span>Resumes received</span><strong>{activePipeline.reduce((sum, counts) => sum + counts.total, 0)}</strong></div>
          </article>
          <article className="metric-card">
            <span className="metric-icon metric-icon-green" aria-hidden="true">✓</span>
            <div><span>Ready to review</span><strong>{activePipeline.reduce((sum, counts) => sum + counts.ready, 0)}</strong></div>
          </article>
          <article className="metric-card">
            <span className="metric-icon metric-icon-amber" aria-hidden="true">!</span>
            <div><span>Need attention</span><strong>{activePipeline.reduce((sum, counts) => sum + counts.failed, 0)}</strong></div>
          </article>
        </section>
      )}
      {showForm && <JobForm onCancel={() => setShowForm(false)} onCreated={addJob} />}
      {error && !loadError && <div className="alert alert-error" role="alert">{error}</div>}
      <section className="content-section roles-section">
        <div className="section-heading workspace-section-heading">
          <div><p className="eyebrow">YOUR PIPELINE</p><h2>{showArchived ? "Archived roles" : "Open roles"}</h2><p>{showArchived ? "Archived roles stay available for review and can be restored at any time." : "Choose a role to review its candidates and scoring."}</p></div>
          <span className="count-pill">{visibleJobs.length} {visibleJobs.length === 1 ? "role" : "roles"}</span>
        </div>
        <div className="role-view-tabs" role="tablist" aria-label="Role status">
          <button type="button" role="tab" aria-selected={!showArchived} className={!showArchived ? "active" : ""} onClick={() => setShowArchived(false)}>Open <span>{activeJobs.length}</span></button>
          <button type="button" role="tab" aria-selected={showArchived} className={showArchived ? "active" : ""} onClick={() => setShowArchived(true)}>Archived <span>{jobs.length - activeJobs.length}</span></button>
        </div>
        {loading ? <div className="loading-card"><span className="spinner" />Loading your workspace…</div> : loadError ? (
          <div className="empty-state workspace-empty-state" role="alert">
            <h3>Couldn’t load your roles</h3>
            <p>{loadError}</p>
            <button className="button button-secondary" onClick={() => window.location.reload()}>Try again</button>
          </div>
        ) : visibleJobs.length === 0 ? (
          <div className="empty-state workspace-empty-state">
            <div className="empty-state-mark" aria-hidden="true">S</div>
            <h3>{showArchived ? "No archived roles" : canCreateJobs ? "Start with a role" : "No open roles in this organization"}</h3>
            <p>{showArchived ? "Roles you archive will appear here. You can restore them whenever you need." : canCreateJobs ? "Set the requirements you want to screen against. You can add resumes and review the ranking next." : "Ask an organization owner, admin, or recruiter to create a role."}</p>
            {!showArchived && canCreateJobs && activeJobs.length === 0 && <button className="button button-primary" onClick={() => setShowForm(true)}>Create your first role <span aria-hidden="true">→</span></button>}
          </div>
        ) : (
          <div className="job-list" role="list" aria-label={showArchived ? "Archived roles" : "Open roles"}>
            <div className="job-list-header" aria-hidden="true"><span>ROLE</span><span>RESUME PIPELINE</span><span>REQUIREMENTS</span><span>STATUS</span><span /></div>
            {visibleJobs.map((job) => {
              const counts = pipelineCounts[job.id];
              return (
                <div className="job-list-row" key={job.id} role="listitem">
                  <Link className="job-list-role" to={`/jobs/${job.id}`}>
                    <span className="role-icon">{job.title.slice(0, 1).toUpperCase()}</span>
                    <span><strong>{job.title}</strong><small>{job.description}</small></span>
                  </Link>
                  <span className="job-list-pipeline">
                    <strong>{counts ? counts.total : "—"}</strong><span>resumes</span>
                    <small>{counts ? `${counts.ready} ready to review` : "Loading pipeline…"}</small>
                  </span>
                  <span className="job-list-requirements">
                    <span>{job.required_skills?.length || 0} required skills</span>
                    <small>{job.min_years_experience}+ years · {job.min_education_level?.replaceAll("_", " ")}</small>
                  </span>
                  <span className={`pipeline-status${counts?.failed ? " needs-attention" : ""}`}>
                    <i aria-hidden="true" />{showArchived ? "Archived" : counts?.failed ? `${counts.failed} need attention` : "Open"}
                  </span>
                  {canCreateJobs && <button type="button" className="button button-secondary button-small role-archive-action" onClick={() => toggleArchived(job)} disabled={archivingJobId === job.id} aria-label={`${showArchived ? "Unarchive" : "Archive"} ${job.title}`}>
                    {archivingJobId === job.id ? "Saving…" : showArchived ? "Unarchive" : "Archive"}
                  </button>}
                </div>
              );
            })}
          </div>
        )}
      </section>
      <section className="decision-note"><span className="decision-note-icon" aria-hidden="true">i</span><p><strong>Human-led screening.</strong> Matching applies consistent, predefined criteria to support shortlisting. You make the final hiring decision. Scores are not conclusions about overall ability, and this system has not been evaluated for fairness.</p></section>
    </AppShell>
  );
}
