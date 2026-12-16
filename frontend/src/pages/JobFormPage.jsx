import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import { FiArrowLeft, FiLock, FiRefreshCw, FiSave, FiZap } from "react-icons/fi";
import { extractApiError } from "../api/errorMessage.js";
import { createJob, extractJobSkills, getJob, getJobQuota, updateJob } from "../api/jobsApi.js";
import GlobalNoticeBanner from "../components/feedback/GlobalNoticeBanner.jsx";
import Badge from "../components/ui/Badge.jsx";
import Button from "../components/ui/Button.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import Field from "../components/ui/Field.jsx";
import Input from "../components/ui/Input.jsx";
import PageHeader from "../components/ui/PageHeader.jsx";
import Select from "../components/ui/Select.jsx";
import Skeleton from "../components/ui/Skeleton.jsx";
import SkillTagInput from "../components/ui/SkillTagInput.jsx";
import Textarea from "../components/ui/Textarea.jsx";
import { useOrganization } from "../hooks/useOrganization.js";
import {
  DEFAULT_JOB_FORM_VALUES,
  EDUCATION_LEVEL_OPTIONS,
  JOB_TITLE_MAX_LENGTH,
  MIN_YEARS_EXPERIENCE_MAX,
  MIN_YEARS_EXPERIENCE_MIN,
  jobToFormValues,
  normalizeRequiredSkills,
  validateJobForm,
} from "../utils/jobDomain.js";
import { canWriteJobs } from "../utils/rolePermissions.js";
import { markScoringStale } from "../utils/scoringState.js";

function mapServerFieldErrors(fieldErrors) {
  if (!fieldErrors || typeof fieldErrors !== "object") return {};
  const mapped = {};
  for (const field of [
    "title",
    "description",
    "required_skills",
    "min_years_experience",
    "min_education_level",
  ]) {
    if (fieldErrors[field]) {
      mapped[field] = fieldErrors[field];
    }
  }
  return mapped;
}

function JobFormWorkspace({ jobId, orgContext }) {
  const isEditMode = Boolean(jobId);
  const navigate = useNavigate();
  const { activeOrganizationId, isActiveOrgSuspended } = orgContext;
  const writable = canWriteJobs(orgContext);

  const [reloadToken, setReloadToken] = useState(0);
  const [loadState, setLoadState] = useState(() => ({
    loaded: !isEditMode,
    error: "",
    notFound: false,
  }));
  const [values, setValues] = useState(() => ({
    ...DEFAULT_JOB_FORM_VALUES,
    required_skills: [],
  }));
  const [fieldErrors, setFieldErrors] = useState({});
  const [submitError, setSubmitError] = useState("");
  const [saving, setSaving] = useState(false);
  const [extractingSkills, setExtractingSkills] = useState(false);
  const [jobQuota, setJobQuota] = useState(null);

  const submittingRef = useRef(false);
  const titleRef = useRef(null);
  const descriptionRef = useRef(null);
  const experienceRef = useRef(null);
  const educationRef = useRef(null);

  useEffect(() => {
    if (!isEditMode || !writable || !activeOrganizationId) return undefined;
    let cancelled = false;

    getJob(jobId)
      .then((job) => {
        if (cancelled) return;
        setValues(jobToFormValues(job));
        setLoadState({ loaded: true, error: "", notFound: false });
      })
      .catch((error) => {
        if (cancelled) return;
        const parsed = extractApiError(error, "Unable to load this job posting for editing.");
        const isNotFound = parsed.status === 404 || error?.message === "Invalid job ID.";
        setLoadState({
          loaded: true,
          error: parsed.message,
          notFound: isNotFound,
        });
      });

    return () => {
      cancelled = true;
    };
  }, [isEditMode, jobId, writable, activeOrganizationId, reloadToken]);

  useEffect(() => {
    if (isEditMode || !writable || !activeOrganizationId) return undefined;
    let cancelled = false;

    getJobQuota()
      .then((quota) => {
        if (cancelled) return;
        setJobQuota(quota);
      })
      .catch(() => {
        // Backend remains authoritative on POST /jobs/ if quota prefetch fails.
      });

    return () => {
      cancelled = true;
    };
  }, [isEditMode, writable, activeOrganizationId]);

  const isQuotaBlocked = Boolean(
    !isEditMode && jobQuota && jobQuota.can_create === false,
  );
  const formDisabled = saving || isQuotaBlocked;

  const cancelPath = isEditMode ? `/jobs/${jobId}` : "/jobs";

  function updateField(name, nextValue) {
    setValues((prev) => ({ ...prev, [name]: nextValue }));
    setFieldErrors((prev) => {
      if (!prev[name]) return prev;
      const next = { ...prev };
      delete next[name];
      return next;
    });
    if (submitError) setSubmitError("");
  }

  async function handleSuggestSkills() {
    if (saving || extractingSkills) return;
    const title = values.title.trim();
    const description = values.description.trim();
    if (!title && !description) return;

    setExtractingSkills(true);
    try {
      const detected = await extractJobSkills({ title, description });
      const merged = normalizeRequiredSkills([...values.required_skills, ...detected]);
      const addedCount = merged.length - values.required_skills.length;

      if (detected.length === 0) {
        toast.info("No matching skills detected in the title or description.");
      } else if (addedCount === 0) {
        toast.info("All detected skills are already in the required skills list.");
      } else {
        updateField("required_skills", merged);
        toast.success(`Added ${addedCount} suggested ${addedCount === 1 ? "skill" : "skills"}.`);
      }
    } catch (error) {
      const parsed = extractApiError(error, "Unable to suggest skills right now.");
      toast.error(parsed.message);
    } finally {
      setExtractingSkills(false);
    }
  }

  function focusFirstError(errors) {
    if (errors.title) {
      titleRef.current?.focus();
    } else if (errors.description) {
      descriptionRef.current?.focus();
    } else if (errors.min_years_experience) {
      experienceRef.current?.focus();
    } else if (errors.min_education_level) {
      educationRef.current?.focus();
    }
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (submittingRef.current || !writable || isQuotaBlocked) return;

    const validation = validateJobForm(values);
    if (!validation.isValid) {
      setFieldErrors(validation.errors);
      setSubmitError("Review the highlighted fields before saving.");
      focusFirstError(validation.errors);
      return;
    }

    submittingRef.current = true;
    setSaving(true);
    setFieldErrors({});
    setSubmitError("");

    try {
      const saved = isEditMode
        ? await updateJob(jobId, validation.payload)
        : await createJob(validation.payload);

      if (isEditMode && saved?.id != null) {
        try {
          markScoringStale(saved.id);
        } catch {
          // Ignore storage restrictions.
        }
      }

      toast.success(isEditMode ? "Job posting updated." : "Job posting created.");
      navigate(`/jobs/${saved.id}`, {
        replace: isEditMode,
        state: {
          jobNotice: isEditMode
            ? "Job posting changes have been saved."
            : "Job posting created.",
          initialJob: saved,
        },
      });
    } catch (error) {
      const parsed = extractApiError(
        error,
        isEditMode
          ? "Unable to save changes to this job posting."
          : "Unable to create this job posting.",
      );
      const nextFieldErrors = mapServerFieldErrors(parsed.fieldErrors);
      setFieldErrors(nextFieldErrors);
      setSubmitError(parsed.message);
      if (!isEditMode && parsed.status === 403) {
        getJobQuota()
          .then((quota) => setJobQuota(quota))
          .catch(() => {});
      }
      focusFirstError(nextFieldErrors);
    } finally {
      submittingRef.current = false;
      setSaving(false);
    }
  }

  if (!writable) {
    return (
      <div className="space-y-6">
        <PageHeader
          title={isEditMode ? "Edit job posting" : "Create job posting"}
          description="Manage structured job requirements for your organization."
        />
        <EmptyState
          icon={FiLock}
          title={isActiveOrgSuspended ? "Organization is suspended" : "Permission required"}
          description={
            isActiveOrgSuspended
              ? "Creating and editing job postings is disabled while this organization is suspended."
              : "Your current role has read-only access. Only recruiters, admins, and owners can create or edit job postings."
          }
          action={
            <Button as={Link} to={cancelPath} variant="secondary">
              <FiArrowLeft className="h-4 w-4" aria-hidden="true" />
              Back to job postings
            </Button>
          }
        />
      </div>
    );
  }

  if (!loadState.loaded) {
    return (
      <div className="space-y-6">
        <PageHeader
          title="Edit job posting"
          description="Loading existing job requirements..."
        />
        <div className="surface-card p-6 space-y-5">
          <Skeleton className="h-5 w-48" label="Loading job posting form" />
          <Skeleton className="h-10 w-full" />
          <Skeleton className="h-32 w-full" />
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Skeleton className="h-10 w-full" />
            <Skeleton className="h-10 w-full" />
          </div>
        </div>
      </div>
    );
  }

  if (loadState.notFound) {
    return (
      <div className="space-y-6">
        <PageHeader
          title="Edit job posting"
          description="The requested job posting could not be found."
        />
        <EmptyState
          title="Job posting not found"
          description="This job posting may have been deleted or belongs to a different organization."
          action={
            <Button as={Link} to="/jobs" variant="secondary">
              <FiArrowLeft className="h-4 w-4" aria-hidden="true" />
              Back to job postings
            </Button>
          }
        />
      </div>
    );
  }

  if (loadState.error) {
    return (
      <div className="space-y-6">
        <PageHeader
          title="Edit job posting"
          description="Unable to load existing job fields."
        />
        <GlobalNoticeBanner
          variant="error"
          title="Could not load job details"
          message={loadState.error}
          action={
            <div className="flex flex-wrap gap-2">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => {
                  setLoadState({ loaded: false, error: "", notFound: false });
                  setReloadToken((token) => token + 1);
                }}
              >
                <FiRefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                Retry
              </Button>
              <Button as={Link} to="/jobs" variant="ghost" size="sm">
                Back to job postings
              </Button>
            </div>
          }
        />
      </div>
    );
  }

  const titleLength = values.title.trim().length;

  return (
    <div className="space-y-6 max-w-5xl">
      <div>
        <Link
          to={cancelPath}
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-ink-secondary hover:text-ink transition-colors mb-3 min-h-9"
        >
          <FiArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
          {isEditMode ? "Back to job details" : "Back to job postings"}
        </Link>
        <PageHeader
          title={isEditMode ? "Edit job posting" : "Create job posting"}
          badge={
            !isEditMode && jobQuota ? (
              <Badge
                variant={isQuotaBlocked ? "warning" : "neutral"}
                dot={isQuotaBlocked}
                className="tabular-nums"
              >
                {jobQuota.used_count} / {jobQuota.max_jobs} jobs used
              </Badge>
            ) : null
          }
          description={
            isEditMode
              ? "Update the complete job specification. Modifying criteria marks existing screening runs for re-scoring."
              : "Define the role title, description, required skills, and baseline qualifications for hybrid_v2 screening."
          }
        />
      </div>

      {isQuotaBlocked && (
        <GlobalNoticeBanner
          variant="warning"
          title="Job description limit reached"
          message={`This organization already has ${jobQuota.used_count} of ${jobQuota.max_jobs} job descriptions (active and archived combined). Delete an existing job before creating a new one.`}
          action={
            <Button as={Link} to="/jobs" variant="secondary" size="sm">
              Manage existing jobs
            </Button>
          }
        />
      )}

      {submitError && (
        <GlobalNoticeBanner
          variant="error"
          title={isEditMode ? "Unable to save changes" : "Unable to create job"}
          message={submitError}
        />
      )}

      <form
        onSubmit={handleSubmit}
        noValidate
        className="space-y-6"
      >
        {/* Section 1: Role Identity & Semantic Scope */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
          <div className="lg:col-span-4 space-y-2">
            <p className="section-kicker">01 / ROLE IDENTITY</p>
            <h2 className="text-sm font-bold text-ink">
              Role identity &amp; scope
            </h2>
            <p className="text-xs text-ink-muted leading-relaxed">
              The job title and description establish the position profile and drive the{" "}
              <strong className="font-semibold text-ink-secondary">30% semantic similarity</strong>{" "}
              component using <span className="font-mono">all-MiniLM-L6-v2</span> embeddings.
            </p>
          </div>

          <div className="lg:col-span-8 surface-card p-5 sm:p-6 space-y-5">
            <Field
              id="job-title"
              label="Job title"
              required
              error={fieldErrors.title}
              helpText={`Clear, specific role title (${titleLength}/${JOB_TITLE_MAX_LENGTH} characters).`}
            >
              <Input
                ref={titleRef}
                id="job-title"
                name="title"
                type="text"
                maxLength={JOB_TITLE_MAX_LENGTH}
                value={values.title}
                disabled={formDisabled}
                invalid={Boolean(fieldErrors.title)}
                aria-describedby={
                  [fieldErrors.title ? "job-title-error" : "", "job-title-help"]
                    .filter(Boolean)
                    .join(" ")
                }
                placeholder="e.g. Senior Backend Engineer (Python / FastAPI)"
                onChange={(event) => updateField("title", event.target.value)}
              />
            </Field>

            <Field
              id="job-description"
              label="Job description"
              required
              error={fieldErrors.description}
              helpText="Summarize responsibilities, domain context, and core expectations."
            >
              <Textarea
                ref={descriptionRef}
                id="job-description"
                name="description"
                rows={7}
                value={values.description}
                disabled={formDisabled}
                invalid={Boolean(fieldErrors.description)}
                aria-describedby={
                  [fieldErrors.description ? "job-description-error" : "", "job-description-help"]
                    .filter(Boolean)
                    .join(" ")
                }
                placeholder="Describe what this role owns, technical stack, and key deliverables..."
                onChange={(event) => updateField("description", event.target.value)}
              />
            </Field>
          </div>
        </div>

        {/* Section 2: Structured Screening Criteria */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
          <div className="lg:col-span-4 space-y-2">
            <p className="section-kicker">02 / SCREENING CRITERIA</p>
            <h2 className="text-sm font-bold text-ink">
              Structured screening criteria
            </h2>
            <p className="text-xs text-ink-muted leading-relaxed">
              These structured fields power the deterministic scoring components:{" "}
              <strong className="font-semibold text-ink-secondary">40% required skills</strong>,{" "}
              <strong className="font-semibold text-ink-secondary">20% experience</strong>, and{" "}
              <strong className="font-semibold text-ink-secondary">10% education</strong>.
            </p>
          </div>

          <div className="lg:col-span-8 surface-card p-5 sm:p-6 space-y-5">
            <Field
              id="job-required-skills"
              label="Required skills"
              optional
              error={fieldErrors.required_skills}
              helpText="Press Enter or comma to add skills. Duplicates are removed automatically regardless of letter case."
            >
              <div className="mb-2.5 flex justify-end">
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  loading={extractingSkills}
                  loadingLabel="Suggesting skills..."
                  disabled={formDisabled || (!values.title.trim() && !values.description.trim())}
                  onClick={handleSuggestSkills}
                >
                  <FiZap className="h-3.5 w-3.5" aria-hidden="true" />
                  Suggest from description
                </Button>
              </div>
              <SkillTagInput
                id="job-required-skills"
                value={values.required_skills}
                disabled={formDisabled}
                invalid={Boolean(fieldErrors.required_skills)}
                describedBy={
                  [
                    fieldErrors.required_skills ? "job-required-skills-error" : "",
                    "job-required-skills-help",
                  ]
                    .filter(Boolean)
                    .join(" ")
                }
                onChange={(nextSkills) => updateField("required_skills", nextSkills)}
              />
            </Field>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-5">
              <Field
                id="job-min-experience"
                label="Minimum years of experience"
                required
                error={fieldErrors.min_years_experience}
                helpText={`Whole number from ${MIN_YEARS_EXPERIENCE_MIN} (no minimum) to ${MIN_YEARS_EXPERIENCE_MAX}.`}
              >
                <Input
                  ref={experienceRef}
                  id="job-min-experience"
                  name="min_years_experience"
                  type="number"
                  inputMode="numeric"
                  min={MIN_YEARS_EXPERIENCE_MIN}
                  max={MIN_YEARS_EXPERIENCE_MAX}
                  step={1}
                  value={values.min_years_experience}
                  disabled={formDisabled}
                  invalid={Boolean(fieldErrors.min_years_experience)}
                  aria-describedby={
                    [
                      fieldErrors.min_years_experience ? "job-min-experience-error" : "",
                      "job-min-experience-help",
                    ]
                      .filter(Boolean)
                      .join(" ")
                  }
                  onChange={(event) => updateField("min_years_experience", event.target.value)}
                />
              </Field>

              <Field
                id="job-min-education"
                label="Minimum education level"
                required
                error={fieldErrors.min_education_level}
                helpText="Baseline academic qualification for this posting."
              >
                <Select
                  ref={educationRef}
                  id="job-min-education"
                  name="min_education_level"
                  value={values.min_education_level}
                  disabled={formDisabled}
                  invalid={Boolean(fieldErrors.min_education_level)}
                  aria-describedby={
                    [
                      fieldErrors.min_education_level ? "job-min-education-error" : "",
                      "job-min-education-help",
                    ]
                      .filter(Boolean)
                      .join(" ")
                  }
                  onChange={(event) => updateField("min_education_level", event.target.value)}
                >
                  {EDUCATION_LEVEL_OPTIONS.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </Select>
              </Field>
            </div>

            <div className="pt-2 flex flex-col-reverse sm:flex-row sm:items-center sm:justify-end gap-2.5">
              <Button
                as={Link}
                to={cancelPath}
                variant="secondary"
                disabled={saving}
              >
                Cancel
              </Button>
              <Button
                type="submit"
                variant="primary"
                disabled={isQuotaBlocked}
                loading={saving}
                loadingLabel={isEditMode ? "Saving changes..." : "Creating job..."}
              >
                <FiSave className="h-4 w-4" aria-hidden="true" />
                {isEditMode ? "Save changes" : "Create job"}
              </Button>
            </div>
          </div>
        </div>
      </form>
    </div>
  );
}

export default function JobFormPage() {
  const { jobId } = useParams();
  const orgContext = useOrganization();
  const key = `${orgContext.activeOrganizationId ?? "none"}:${jobId ?? "new"}`;

  return <JobFormWorkspace key={key} jobId={jobId} orgContext={orgContext} />;
}
