import { useCallback, useEffect, useId, useRef, useState } from "react";
import { toast } from "sonner";
import {
  LuCircleCheck,
  LuFileText,
  LuInfo,
  LuRefreshCw,
  LuRotateCcw,
  LuSave,
  LuSlidersHorizontal,
  LuTrash2,
  LuTriangleAlert,
  LuX,
} from "react-icons/lu";
import { upsertCandidateDecision } from "../../api/decisionsApi.js";
import { extractApiError } from "../../api/errorMessage.js";
import {
  getResumeText,
  reparseResume,
  updateResumeSkills,
} from "../../api/resumesApi.js";
import { formatJobDate } from "../../utils/jobDomain.js";
import {
  MAX_RESUME_SKILLS,
  MAX_RESUME_SKILL_LENGTH,
  formatResumeEducation,
  formatResumeExperience,
  getResumeActionPermissions,
  getResumeStatusMeta,
  hasParseWarnings,
  parseResumeDataSafe,
  validateResumeSkills,
} from "../../utils/resumeDomain.js";
import { canWriteJobs } from "../../utils/rolePermissions.js";
import { markScoringStale } from "../../utils/scoringState.js";
import {
  CANDIDATE_STAGE_OPTIONS,
  CANONICAL_WEIGHT_COMPONENTS,
  HYBRID_V2_DEFAULT_WEIGHTS,
  formatScoreValue,
  formatWeightPercent,
} from "../../utils/screeningDomain.js";
import { handleHorizontalTabKeyDown } from "../../utils/tabKeyboard.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import Badge from "../ui/Badge.jsx";
import Button from "../ui/Button.jsx";
import Field from "../ui/Field.jsx";
import Skeleton from "../ui/Skeleton.jsx";
import SkillTagInput from "../ui/SkillTagInput.jsx";

const FOCUSABLE_SELECTOR = [
  'a[href]:not([tabindex="-1"])',
  'button:not(:disabled):not([tabindex="-1"])',
  'select:not(:disabled):not([tabindex="-1"])',
  'input:not(:disabled):not([tabindex="-1"])',
  'textarea:not(:disabled):not([tabindex="-1"])',
  '[tabindex]:not([tabindex="-1"])',
].join(", ");

const TABS = [
  { id: "overview", label: "Overview", icon: LuInfo },
  { id: "text", label: "Extracted text", icon: LuFileText },
  { id: "skills", label: "Skills review", icon: LuSlidersHorizontal },
];

function ResumeDetailPanel({
  jobId,
  resume,
  decision = null,
  screeningResult = null,
  activeWeights = null,
  initialTab = "overview",
  orgContext,
  titleId,
  closeButtonRef,
  onClose,
  onDecisionUpdated,
  onResumeUpdated,
  onRequestDelete,
  onBusyChange,
}) {
  const parsed = parseResumeDataSafe(resume.parsed_data);
  const statusMeta = getResumeStatusMeta(resume.status);
  const needsReview = hasParseWarnings(resume, parsed);
  const permissions = getResumeActionPermissions(resume, orgContext);

  const [activeTab, setActiveTab] = useState(() =>
    TABS.some((t) => t.id === initialTab) ? initialTab : "overview",
  );

  // Lazy-loaded extracted text state
  const [textReloadToken, setTextReloadToken] = useState(0);
  const [textState, setTextState] = useState({
    loadedKey: null,
    text: "",
    error: "",
  });
  const textFetchKey =
    activeTab === "text" && permissions.canViewText
      ? `${resume.id}:${textReloadToken}`
      : null;
  const textLoading = Boolean(textFetchKey && textState.loadedKey !== textFetchKey);

  // Skills editor state
  const [skillsDraft, setSkillsDraft] = useState(() => parsed.skills);
  const [skillsDirty, setSkillsDirty] = useState(false);
  const [skillsError, setSkillsError] = useState("");
  const [skillsSuccess, setSkillsSuccess] = useState("");
  const [savingSkills, setSavingSkills] = useState(false);
  const savingSkillsRef = useRef(false);

  // Reparse state
  const [confirmingReparse, setConfirmingReparse] = useState(false);
  const [reparsing, setReparsing] = useState(false);
  const [reparseError, setReparseError] = useState("");
  const [reparseNotice, setReparseNotice] = useState("");
  const reparsingRef = useRef(false);

  // Recruiter stage & notes state
  const canEditDecision = canWriteJobs(orgContext);
  const [stageDraft, setStageDraft] = useState(null);
  const [notesDraft, setNotesDraft] = useState(null);
  const [savingDecision, setSavingDecision] = useState(false);
  const [decisionError, setDecisionError] = useState("");
  const displayedStage = stageDraft ?? decision?.stage ?? "unreviewed";
  const displayedNotes = notesDraft ?? decision?.notes ?? "";
  const decisionDirty =
    (stageDraft !== null && stageDraft !== (decision?.stage ?? "unreviewed"))
    || (notesDraft !== null && notesDraft !== (decision?.notes ?? ""));

  async function handleSaveDecision() {
    if (!canEditDecision || savingDecision) return;
    setSavingDecision(true);
    setDecisionError("");
    try {
      const saved = await upsertCandidateDecision(jobId, resume.id, {
        stage: displayedStage,
        notes: displayedNotes,
      });
      setStageDraft(null);
      setNotesDraft(null);
      onDecisionUpdated?.(saved);
      toast.success("Candidate stage and notes saved.");
    } catch (error) {
      const parsedErr = extractApiError(error, "Unable to save candidate stage and notes.");
      setDecisionError(parsedErr.message);
    } finally {
      setSavingDecision(false);
    }
  }

  const displayedSkills = skillsDirty ? skillsDraft : parsed.skills;
  const isBusy = savingSkills || reparsing || savingDecision;

  useEffect(() => {
    onBusyChange?.(isBusy);
  }, [isBusy, onBusyChange]);

  useEffect(() => {
    if (!textFetchKey) return undefined;
    let cancelled = false;

    getResumeText(jobId, resume.id)
      .then((data) => {
        if (cancelled) return;
        setTextState({
          loadedKey: textFetchKey,
          text: typeof data?.text === "string" ? data.text : "",
          error: "",
        });
      })
      .catch((error) => {
        if (cancelled) return;
        const parsedErr = extractApiError(
          error,
          "Unable to retrieve extracted resume text.",
        );
        setTextState({
          loadedKey: textFetchKey,
          text: "",
          error: parsedErr.message,
        });
      });

    return () => {
      cancelled = true;
    };
  }, [jobId, resume.id, textFetchKey]);

  async function handleSaveSkills() {
    if (!permissions.canEditSkills || savingSkillsRef.current) return;

    const validation = validateResumeSkills(displayedSkills);
    if (!validation.isValid) {
      setSkillsError(validation.error);
      setSkillsSuccess("");
      return;
    }

    savingSkillsRef.current = true;
    setSavingSkills(true);
    setSkillsError("");
    setSkillsSuccess("");

    try {
      const updated = await updateResumeSkills(jobId, resume.id, validation.skills);
      markScoringStale(jobId);
      const updatedParsed = parseResumeDataSafe(updated?.parsed_data);
      setSkillsDraft(updatedParsed.skills);
      setSkillsDirty(false);
      setSkillsSuccess("Skills saved and marked as reviewed.");
      toast.success("Skills saved and marked as reviewed.");
      onResumeUpdated?.(updated);
    } catch (error) {
      const parsedErr = extractApiError(
        error,
        "Unable to save updated skills.",
      );
      setSkillsError(parsedErr.message);
    } finally {
      savingSkillsRef.current = false;
      setSavingSkills(false);
    }
  }

  async function handleConfirmReparse() {
    if (!permissions.canReparse || reparsingRef.current) return;

    reparsingRef.current = true;
    setReparsing(true);
    setReparseError("");
    setReparseNotice("");

    try {
      const updated = await reparseResume(jobId, resume.id);
      markScoringStale(jobId);
      const updatedParsed = parseResumeDataSafe(updated?.parsed_data);
      setSkillsDraft(updatedParsed.skills);
      setSkillsDirty(false);
      setConfirmingReparse(false);
      const nextStatusLabel = getResumeStatusMeta(updated?.status).label;
      setReparseNotice(
        `Resume reparsed (server status: ${nextStatusLabel}). Extracted fields have been refreshed.`,
      );
      toast.success("Resume reparsed.");
      onResumeUpdated?.(updated);
    } catch (error) {
      const parsedErr = extractApiError(
        error,
        "Unable to reparse this resume right now.",
      );
      setReparseError(parsedErr.message);
    } finally {
      reparsingRef.current = false;
      setReparsing(false);
    }
  }

  return (
    <div className="flex h-full min-h-0 flex-1 flex-col bg-surface">
      {/* Drawer Header */}
      <div className="px-5 sm:px-6 py-4 sm:py-5 border-b border-line flex items-start justify-between gap-4 shrink-0">
        <div className="min-w-0 space-y-2">
          <h2 id={titleId} className="text-base font-bold text-ink break-words">
            {resume.filename}
          </h2>
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant={statusMeta.variant}>{statusMeta.label}</Badge>
            {needsReview && (
              <Badge variant="warning" icon={LuTriangleAlert}>
                Needs review
              </Badge>
            )}
            {parsed.skills_reviewed && (
              <Badge variant="success" icon={LuCircleCheck}>
                Skills reviewed
              </Badge>
            )}
          </div>
        </div>
        <button
          ref={closeButtonRef}
          type="button"
          disabled={isBusy}
          onClick={onClose}
          aria-label="Close resume details"
          className="min-h-10 min-w-10 -mr-2 -mt-1 inline-flex items-center justify-center rounded-md text-ink-muted hover:text-ink hover:bg-surface-subtle transition-colors shrink-0 disabled:opacity-50"
        >
          <LuX className="h-5 w-5" aria-hidden="true" />
        </button>
      </div>

      {/* Embedded hybrid_v2 Screening Context Strip */}
      {screeningResult && (
        <div className="px-5 sm:px-6 py-3.5 border-b border-line bg-surface-subtle/50 space-y-2.5 shrink-0">
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-2.5 min-w-0">
              <span className="inline-flex h-6 min-w-6 items-center justify-center rounded-full bg-ink px-2 font-mono text-[11px] font-semibold text-white tabular-nums">
                #{screeningResult.rank}
              </span>
              <span className="text-[13px] font-semibold text-ink truncate">
                {screeningResult.candidate_name || resume.filename}
              </span>
            </div>
            <span className="font-mono text-sm font-semibold text-ink tabular-nums shrink-0">
              {formatScoreValue(screeningResult.overall_score)} / 100
            </span>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
            {CANONICAL_WEIGHT_COMPONENTS.map((comp) => {
              const weights = activeWeights ?? HYBRID_V2_DEFAULT_WEIGHTS;
              const scoreVal = screeningResult[`${comp.key}_score`];
              return (
                <div
                  key={comp.key}
                  className="rounded-lg border border-line bg-surface px-2.5 py-2 space-y-0.5 text-[11px]"
                >
                  <div className="text-ink-muted">
                    {comp.shortLabel} ({formatWeightPercent(weights[comp.key] ?? comp.defaultWeight)})
                  </div>
                  <div className="font-mono text-[12.5px] font-semibold text-ink tabular-nums">
                    {formatScoreValue(scoreVal)}
                  </div>
                </div>
              );
            })}
          </div>
          <p className="text-[10.5px] text-ink-muted leading-snug">
            Advisory hybrid_v2 score · Human review required (does not establish ability or fairness).
          </p>
        </div>
      )}

      {/* Tab Navigation */}
      <div
        role="tablist"
        aria-label="Resume detail sections"
        className="px-5 sm:px-6 pt-3 border-b border-line flex items-center gap-2 overflow-x-auto shrink-0"
      >
        {TABS.map((tab) => {
          const Icon = tab.icon;
          const selected = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              id={`resume-tab-${tab.id}`}
              type="button"
              role="tab"
              aria-selected={selected}
              aria-controls={`resume-tabpanel-${tab.id}`}
              tabIndex={selected ? 0 : -1}
              onClick={() => setActiveTab(tab.id)}
              onKeyDown={(event) =>
                handleHorizontalTabKeyDown(
                  event,
                  TABS.map((item) => item.id),
                  tab.id,
                  setActiveTab,
                  "resume-tab-",
                )
              }
              className={`inline-flex items-center gap-1.5 px-3.5 py-2.5 text-xs font-semibold border-b-2 transition-colors whitespace-nowrap -mb-px ${
                selected
                  ? "border-brand text-brand"
                  : "border-transparent text-ink-secondary hover:text-ink"
              }`}
            >
              <Icon className="h-3.5 w-3.5" aria-hidden="true" />
              {tab.label}
            </button>
          );
        })}
      </div>

      {/* Scrollable Body */}
      <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain p-5 sm:p-6 space-y-6">
        {activeTab === "overview" && (
          <div
            id="resume-tabpanel-overview"
            role="tabpanel"
            aria-labelledby="resume-tab-overview"
            className="space-y-6"
          >
            {reparseNotice && (
              <GlobalNoticeBanner
                variant="success"
                title="Reparse complete"
                message={reparseNotice}
                onDismiss={() => setReparseNotice("")}
              />
            )}

            {reparseError && (
              <GlobalNoticeBanner
                variant="error"
                title="Reparse failed"
                message={reparseError}
                onDismiss={() => setReparseError("")}
              />
            )}

            {resume.status === "failed" && resume.failure_reason && (
              <GlobalNoticeBanner
                variant="error"
                title="Processing failed"
                message={resume.failure_reason}
              />
            )}

            {needsReview && (
              <GlobalNoticeBanner
                variant="warning"
                title="Extraction may be incomplete"
                message={parsed.parse_warnings.join(" ")}
                action={
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={() =>
                      setActiveTab(permissions.canEditSkills ? "skills" : "text")
                    }
                  >
                    {permissions.canEditSkills ? "Review skills" : "View extracted text"}
                  </Button>
                }
              />
            )}

            <dl className="divide-y divide-line rounded-xl border border-line text-sm">
              <div className="px-4 sm:px-5 py-3.5 grid grid-cols-1 sm:grid-cols-3 gap-1.5 sm:gap-4">
                <dt className="text-xs font-semibold text-ink-muted">Filename</dt>
                <dd className="sm:col-span-2 text-ink font-medium break-words">
                  {resume.filename}
                </dd>
              </div>
              <div className="px-4 sm:px-5 py-3.5 grid grid-cols-1 sm:grid-cols-3 gap-1.5 sm:gap-4">
                <dt className="text-xs font-semibold text-ink-muted">Processing status</dt>
                <dd className="sm:col-span-2 space-y-1">
                  <Badge variant={statusMeta.variant}>{statusMeta.label}</Badge>
                  <p className="text-xs text-ink-muted">{statusMeta.description}</p>
                </dd>
              </div>
              <div className="px-4 sm:px-5 py-3.5 grid grid-cols-1 sm:grid-cols-3 gap-1.5 sm:gap-4">
                <dt className="text-xs font-semibold text-ink-muted">Candidate name</dt>
                <dd className="sm:col-span-2 text-ink break-words">
                  {parsed.name || <span className="text-ink-muted">Not extracted</span>}
                </dd>
              </div>
              <div className="px-4 sm:px-5 py-3.5 grid grid-cols-1 sm:grid-cols-3 gap-1.5 sm:gap-4">
                <dt className="text-xs font-semibold text-ink-muted">Email</dt>
                <dd className="sm:col-span-2 text-ink-secondary break-words">
                  {parsed.email || <span className="text-ink-muted">Not extracted</span>}
                </dd>
              </div>
              <div className="px-4 sm:px-5 py-3.5 grid grid-cols-1 sm:grid-cols-3 gap-1.5 sm:gap-4">
                <dt className="text-xs font-semibold text-ink-muted">Phone</dt>
                <dd className="sm:col-span-2 text-ink-secondary break-words">
                  {parsed.phone || <span className="text-ink-muted">Not extracted</span>}
                </dd>
              </div>
              <div className="px-4 sm:px-5 py-3.5 grid grid-cols-1 sm:grid-cols-3 gap-1.5 sm:gap-4">
                <dt className="text-xs font-semibold text-ink-muted">Experience</dt>
                <dd className="sm:col-span-2 text-ink">
                  {formatResumeExperience(parsed.years_experience)}
                </dd>
              </div>
              <div className="px-4 sm:px-5 py-3.5 grid grid-cols-1 sm:grid-cols-3 gap-1.5 sm:gap-4">
                <dt className="text-xs font-semibold text-ink-muted">Education</dt>
                <dd className="sm:col-span-2 text-ink">
                  {formatResumeEducation(parsed.education_level, parsed.education_in_progress)}
                </dd>
              </div>
              <div className="px-4 sm:px-5 py-3.5 grid grid-cols-1 sm:grid-cols-3 gap-1.5 sm:gap-4">
                <dt className="text-xs font-semibold text-ink-muted">Uploaded</dt>
                <dd className="sm:col-span-2 text-ink-secondary">
                  {formatJobDate(resume.uploaded_at)}
                </dd>
              </div>
            </dl>

            <div className="rounded-xl border border-line bg-surface-subtle/50 p-4 sm:p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-xs font-semibold text-ink-secondary">
                  Pipeline stage &amp; notes
                </h3>
                {decision?.updated_by_name && (
                  <span className="text-[11px] text-ink-muted">
                    Updated by {decision.updated_by_name}
                  </span>
                )}
              </div>

              {decisionError && (
                <GlobalNoticeBanner
                  variant="error"
                  message={decisionError}
                  onDismiss={() => setDecisionError("")}
                />
              )}

              {canEditDecision ? (
                <div className="space-y-3">
                  <div>
                    <label
                      htmlFor={`drawer-stage-${resume.id}`}
                      className="block text-xs font-medium text-ink-secondary mb-1"
                    >
                      Stage
                    </label>
                    <select
                      id={`drawer-stage-${resume.id}`}
                      value={displayedStage}
                      disabled={savingDecision}
                      onChange={(event) => {
                        setStageDraft(event.target.value);
                        setDecisionError("");
                      }}
                      className="w-full rounded-lg border border-line bg-surface px-3 py-2 text-xs font-medium text-ink focus:border-brand focus:outline-none"
                    >
                      {CANDIDATE_STAGE_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label
                      htmlFor={`drawer-notes-${resume.id}`}
                      className="block text-xs font-medium text-ink-secondary mb-1"
                    >
                      Recruiter notes
                    </label>
                    <textarea
                      id={`drawer-notes-${resume.id}`}
                      rows={3}
                      maxLength={2000}
                      value={displayedNotes}
                      disabled={savingDecision}
                      placeholder="Add interview feedback or evaluation notes..."
                      onChange={(event) => {
                        setNotesDraft(event.target.value);
                        setDecisionError("");
                      }}
                      className="w-full rounded-lg border border-line bg-surface px-3 py-2 text-xs text-ink placeholder:text-ink-muted focus:border-brand focus:outline-none"
                    />
                  </div>

                  <div className="flex justify-end gap-2">
                    <Button
                      type="button"
                      variant="primary"
                      size="sm"
                      disabled={!decisionDirty || savingDecision}
                      loading={savingDecision}
                      loadingLabel="Saving..."
                      onClick={handleSaveDecision}
                    >
                      <LuSave className="h-3.5 w-3.5" aria-hidden="true" />
                      Save decision
                    </Button>
                  </div>
                </div>
              ) : (
                <div className="space-y-2 text-xs">
                  <div>
                    <Badge
                      variant={
                        CANDIDATE_STAGE_OPTIONS.find((o) => o.value === displayedStage)
                          ?.badgeVariant ?? "neutral"
                      }
                    >
                      {CANDIDATE_STAGE_OPTIONS.find((o) => o.value === displayedStage)?.label ??
                        displayedStage}
                    </Badge>
                  </div>
                  <p className="text-ink-secondary whitespace-pre-wrap break-words">
                    {displayedNotes || "No recruiter notes recorded yet."}
                  </p>
                </div>
              )}
            </div>

            {(permissions.canReparse || permissions.canDelete) && (
              <div className="rounded-xl border border-line bg-surface-subtle/50 p-4 sm:p-5 space-y-3.5">
                <h3 className="text-xs font-semibold text-ink-secondary">Resume actions</h3>

                {confirmingReparse ? (
                  <div className="rounded-md border border-warning-border bg-warning-bg p-3.5 space-y-3">
                    <p className="text-xs text-warning-text leading-relaxed">
                      Reparsing re-runs field and skill extraction from the stored resume text and resets manual skill edits. Continue?
                    </p>
                    <div className="flex flex-wrap gap-2">
                      <Button
                        type="button"
                        variant="primary"
                        size="sm"
                        loading={reparsing}
                        loadingLabel="Reparsing..."
                        onClick={handleConfirmReparse}
                      >
                        <LuRotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                        Confirm reparse
                      </Button>
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        disabled={reparsing}
                        onClick={() => setConfirmingReparse(false)}
                      >
                        Cancel
                      </Button>
                    </div>
                  </div>
                ) : (
                  <div className="flex flex-wrap items-center gap-2.5">
                    {permissions.canReparse && (
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        disabled={isBusy}
                        onClick={() => {
                          setReparseError("");
                          setConfirmingReparse(true);
                        }}
                      >
                        <LuRotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                        Reparse resume
                      </Button>
                    )}
                    {permissions.canDelete && (
                      <Button
                        type="button"
                        variant="danger"
                        size="sm"
                        disabled={isBusy}
                        onClick={() => onRequestDelete?.(resume)}
                      >
                        <LuTrash2 className="h-3.5 w-3.5" aria-hidden="true" />
                        Delete resume
                      </Button>
                    )}
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        {activeTab === "text" && (
          <div
            id="resume-tabpanel-text"
            role="tabpanel"
            aria-labelledby="resume-tab-text"
            className="space-y-5"
          >
            {!permissions.canViewText ? (
              <GlobalNoticeBanner
                variant="info"
                title="Extracted text is not ready yet"
                message={
                  resume.status === "failed"
                    ? "Extracted text is unavailable because processing failed for this resume."
                    : "Extracted text becomes available once background processing completes."
                }
              />
            ) : textLoading ? (
              <div className="space-y-2.5">
                <Skeleton className="h-4 w-48" label="Loading extracted resume text" />
                <Skeleton className="h-4 w-full" />
                <Skeleton className="h-4 w-11/12" />
                <Skeleton className="h-4 w-5/6" />
                <Skeleton className="h-4 w-full" />
              </div>
            ) : textState.error ? (
              <GlobalNoticeBanner
                variant="error"
                title="Unable to load extracted text"
                message={textState.error}
                action={
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={() => setTextReloadToken((token) => token + 1)}
                  >
                    <LuRefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                    Retry
                  </Button>
                }
              />
            ) : !textState.text.trim() ? (
              <GlobalNoticeBanner
                variant="warning"
                title="No extracted text"
                message="The server returned empty text for this resume."
              />
            ) : (
              <div className="space-y-3">
                <p className="text-xs text-ink-muted leading-relaxed">
                  Original uploaded files are deleted after extraction for privacy. Below is the stored plain text extracted by the backend.
                </p>
                <div className="rounded-xl border border-line bg-surface-subtle/50 p-4 sm:p-5">
                  <pre className="whitespace-pre-wrap break-words font-sans text-sm text-ink-secondary leading-relaxed m-0">
                    {textState.text}
                  </pre>
                </div>
              </div>
            )}
          </div>
        )}

        {activeTab === "skills" && (
          <div
            id="resume-tabpanel-skills"
            role="tabpanel"
            aria-labelledby="resume-tab-skills"
            className="space-y-5"
          >
            {skillsSuccess && (
              <GlobalNoticeBanner
                variant="success"
                message={skillsSuccess}
                onDismiss={() => setSkillsSuccess("")}
              />
            )}

            {skillsError && (
              <GlobalNoticeBanner
                variant="error"
                title="Unable to save skills"
                message={skillsError}
                onDismiss={() => setSkillsError("")}
              />
            )}

            {resume.status !== "done" ? (
              <GlobalNoticeBanner
                variant="info"
                title="Skills review unavailable"
                message={
                  resume.status === "failed"
                    ? "Skills cannot be reviewed because resume processing failed."
                    : "Skills can be reviewed once background processing completes."
                }
              />
            ) : !parsed.hasParsedObject ? (
              <GlobalNoticeBanner
                variant="warning"
                title="No parsed data available"
                message="This resume has no parsed metadata to edit. Try reparsing the resume if you have write permissions."
              />
            ) : permissions.canEditSkills ? (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <span className="text-ink-muted">
                    Review status:{" "}
                    <strong className="text-ink">
                      {parsed.skills_reviewed ? "Reviewed" : "Not yet reviewed"}
                    </strong>
                  </span>
                  <span className="text-ink-muted tabular-nums">
                    {displayedSkills.length} / {MAX_RESUME_SKILLS} skills
                  </span>
                </div>

                <Field
                  id={`resume-skills-input-${resume.id}`}
                  label="Extracted skills"
                  helpText={`Add or remove skills (max ${MAX_RESUME_SKILLS} skills, up to ${MAX_RESUME_SKILL_LENGTH} characters each). Saving normalizes skills on the server and marks them reviewed.`}
                >
                  <SkillTagInput
                    id={`resume-skills-input-${resume.id}`}
                    value={displayedSkills}
                    disabled={savingSkills}
                    listLabel="Extracted candidate skills"
                    listName="candidate skills list"
                    placeholder="Add a skill and press Enter or comma"
                    onChange={(next) => {
                      setSkillsDraft(next);
                      setSkillsDirty(true);
                      setSkillsError("");
                      setSkillsSuccess("");
                    }}
                  />
                </Field>

                <div className="flex flex-wrap items-center justify-end gap-2 pt-2 border-t border-line">
                  {skillsDirty && (
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      disabled={savingSkills}
                      onClick={() => {
                        setSkillsDraft(parsed.skills);
                        setSkillsDirty(false);
                        setSkillsError("");
                      }}
                    >
                      Reset changes
                    </Button>
                  )}
                  <Button
                    type="button"
                    variant="primary"
                    size="sm"
                    loading={savingSkills}
                    loadingLabel="Saving skills..."
                    onClick={handleSaveSkills}
                  >
                    <LuSave className="h-3.5 w-3.5" aria-hidden="true" />
                    Save skills
                  </Button>
                </div>
              </div>
            ) : (
              <div className="space-y-3">
                <GlobalNoticeBanner
                  variant="info"
                  title="Read-only skills view"
                  message="Your current role or organization status does not permit editing extracted skills."
                />
                {parsed.skills.length === 0 ? (
                  <p className="text-sm text-ink-muted">No skills were extracted for this resume.</p>
                ) : (
                  <ul className="flex flex-wrap gap-2">
                    {parsed.skills.map((skill) => (
                      <li key={skill} className="max-w-full">
                        <Badge variant="brand" className="max-w-full whitespace-normal break-words">
                          {skill}
                        </Badge>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

export default function ResumeDetailDrawer({
  open,
  mode = "overlay",
  jobId,
  resume,
  decision = null,
  screeningResult = null,
  activeWeights = null,
  initialTab = "overview",
  orgContext,
  onClose,
  onDecisionUpdated,
  onResumeUpdated,
  onRequestDelete,
}) {
  const titleId = useId();
  const drawerRef = useRef(null);
  const closeButtonRef = useRef(null);
  const onCloseRef = useRef(onClose);
  const busyRef = useRef(false);
  const isDocked = mode === "docked";
  const isOpen = Boolean(open && resume);
  const handleBusyChange = useCallback((nextBusy) => {
    busyRef.current = nextBusy;
  }, []);

  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    if (!isOpen || isDocked) return undefined;

    const previouslyFocused = document.activeElement;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeButtonRef.current?.focus();

    function handleKeyDown(event) {
      if (event.key === "Escape") {
        if (!busyRef.current) {
          event.preventDefault();
          onCloseRef.current?.();
        }
        return;
      }

      if (event.key !== "Tab" || !drawerRef.current) return;

      const focusable = Array.from(
        drawerRef.current.querySelectorAll(FOCUSABLE_SELECTOR),
      );
      if (focusable.length === 0) return;

      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      const active = document.activeElement;

      if (event.shiftKey) {
        if (active === first || !drawerRef.current.contains(active)) {
          event.preventDefault();
          last.focus();
        }
      } else if (active === last || !drawerRef.current.contains(active)) {
        event.preventDefault();
        first.focus();
      }
    }

    document.addEventListener("keydown", handleKeyDown);

    return () => {
      document.body.style.overflow = previousOverflow;
      document.removeEventListener("keydown", handleKeyDown);
      if (previouslyFocused && typeof previouslyFocused.focus === "function") {
        previouslyFocused.focus();
      }
    };
  }, [isOpen, isDocked]);

  if (!open || !resume) return null;

  const panelElement = (
    <ResumeDetailPanel
      key={`${resume.id}:${initialTab}`}
      jobId={jobId}
      resume={resume}
      decision={decision}
      screeningResult={screeningResult}
      activeWeights={activeWeights}
      initialTab={initialTab}
      orgContext={orgContext}
      titleId={titleId}
      closeButtonRef={closeButtonRef}
      onClose={onClose}
      onDecisionUpdated={onDecisionUpdated}
      onResumeUpdated={onResumeUpdated}
      onRequestDelete={onRequestDelete}
      onBusyChange={handleBusyChange}
    />
  );

  if (isDocked) {
    return (
      <aside
        ref={drawerRef}
        aria-label="Candidate inspector"
        className="surface-card rounded-[16px] overflow-hidden h-[calc(100vh-var(--topbar-height)-2.5rem)] min-h-0 shadow-[var(--shadow-sm)] flex flex-col"
      >
        {panelElement}
      </aside>
    );
  }

  return (
    <div
      className="fixed inset-0 z-[var(--z-modal)] flex justify-end"
      role="dialog"
      aria-modal="true"
      aria-labelledby={titleId}
    >
      <div
        className="modal-backdrop fixed inset-0 bg-[var(--scrim-subtle,rgba(17,17,17,0.30))] backdrop-blur-[2px]"
        aria-hidden="true"
        onClick={() => {
          if (!busyRef.current) onClose?.();
        }}
      />
      <aside
        ref={drawerRef}
        className="drawer-panel-right relative z-10 w-full max-w-xl h-full border-l border-line shadow-[var(--shadow-drawer)]"
      >
        {panelElement}
      </aside>
    </div>
  );
}
