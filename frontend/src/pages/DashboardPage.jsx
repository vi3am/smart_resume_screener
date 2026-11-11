import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { LuSparkles } from "react-icons/lu";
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
  const { activeOrganization } = useOrganization();
  const canCreateJobs = ["owner", "admin", "recruiter"].includes(activeOrganization?.role);
  const [jobs, setJobs] = useState([]);
  const [pipelineCounts, setPipelineCounts] = useState({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [showForm, setShowForm] = useState(false);
  const navigate = useNavigate();

  useEffect(() => {
    let active = true;
    client.get("/jobs/")
      .then(async ({ data }) => {
        if (!active) return;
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
      })
      .catch((requestError) => {
        const detail = requestError.response?.data?.detail;
        if (active) setError(typeof detail === "string" ? detail : "Could not load your roles.");
      })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);

  const addJob = (job) => {
    setJobs((current) => [job, ...current]);
    setPipelineCounts((current) => ({ ...current, [job.id]: { total: 0, ready: 0, failed: 0 } }));
    setShowForm(false);
    navigate(`/jobs/${job.id}`);
  };

  return (
    <AppShell>
      <section className="welcome-row">
        <div><p className="eyebrow">RECRUITER WORKSPACE</p><h1>Your hiring, all in one place.</h1><p className="page-lede">Manage roles and keep candidate reviews moving.</p></div>
        {canCreateJobs && <button className="button button-primary create-button" onClick={() => setShowForm((shown) => !shown)}><span className="plus">＋</span> Create a role</button>}
      </section>
      {!loading && jobs.length > 0 && <section className="workspace-overview" aria-label="Workspace overview">
        <div><span className="overview-icon">▦</span><span><strong>{jobs.length}</strong><small>Open roles</small></span></div>
        <div><span className="overview-icon">◉</span><span><strong>{Object.values(pipelineCounts).reduce((sum, counts) => sum + (counts?.total || 0), 0)}</strong><small>Resumes received</small></span></div>
        <div><span className="overview-icon">✓</span><span><strong>{Object.values(pipelineCounts).reduce((sum, counts) => sum + (counts?.ready || 0), 0)}</strong><small>Ready to review</small></span></div>
      </section>}
      {showForm && <JobForm onCancel={() => setShowForm(false)} onCreated={addJob} />}
      {error && <div className="alert alert-error" role="alert">{error}<button className="alert-retry" onClick={() => window.location.reload()}>Reload</button></div>}
      <section className="roles-section">
        <div className="section-heading"><div><h2>Open roles</h2><p>Your job postings and candidate pipelines</p></div><span className="count-pill">{jobs.length} {jobs.length === 1 ? "role" : "roles"}</span></div>
        {loading ? <div className="loading-card"><span className="spinner" />Loading your workspace…</div> : jobs.length === 0 ? (
          <div className="empty-state"><div className="empty-illustration"><span>▤</span><i>✦</i></div><h3>{canCreateJobs ? "Your first shortlist starts with a role" : "No roles in this organization yet"}</h3><p>{canCreateJobs ? "Create a job posting to upload resumes and compare candidates against what matters." : "Ask an organization owner, admin, or recruiter to create a role."}</p>{canCreateJobs && <button className="button button-primary" onClick={() => setShowForm(true)}>Create your first role <span aria-hidden="true">→</span></button>}</div>
        ) : (
          <div className="role-grid">{jobs.map((job) => {
            const counts = pipelineCounts[job.id];
            return <Link className="role-card" to={`/jobs/${job.id}`} key={job.id}>
              <div className="role-card-top"><span className="role-icon">{job.title.slice(0, 1).toUpperCase()}</span><span className="role-arrow" aria-hidden="true">↗</span></div>
              <div className="role-card-heading"><h3>{job.title}</h3><span className="role-status"><span className="meta-dot" />Open</span></div>
              <p className="role-description">{job.description}</p>
              <div className="role-meta"><span>{job.required_skills?.length || 0} required skills</span><span>{job.min_years_experience}+ yrs experience</span></div>
              <div className="role-pipeline"><span><strong>{counts ? counts.total : "—"}</strong> candidates</span><span><strong>{counts ? counts.ready : "—"}</strong> ready to review</span>{counts?.failed > 0 && <span className="pipeline-attention">{counts.failed} need attention</span>}</div>
            </Link>;
          })}</div>
        )}
      </section>
      <section className="tip-banner"><div className="tip-mark"><LuSparkles aria-hidden="true" /></div><div><strong>Shortlisting support, not a hiring decision.</strong><p>Matching uses consistent, predefined criteria. You make the final hiring decision; a score is not a conclusion about a candidate’s overall ability. The system has not been evaluated for fairness.</p></div></section>
    </AppShell>
  );
}
