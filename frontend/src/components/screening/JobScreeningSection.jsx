import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { FiCpu, FiRefreshCw } from "react-icons/fi";
import { extractApiError } from "../../api/errorMessage.js";
import { createScoringRun, getLatestScoringRun } from "../../api/scoringApi.js";
import { parseResumeDataSafe } from "../../utils/resumeDomain.js";
import { canWriteJobs } from "../../utils/rolePermissions.js";
import { clearScoringStale, isScoringStale } from "../../utils/scoringState.js";
import {
  HYBRID_V2_DEFAULT_WEIGHTS,
  SUPPORTED_SCORING_METHOD,
  classifyLatestRunError,
  getEligibleResumes,
  pruneShortlistSelection,
  resolveScoringStaleness,
  toggleShortlistSelection,
} from "../../utils/screeningDomain.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import Button from "../ui/Button.jsx";
import EmptyState from "../ui/EmptyState.jsx";
import Skeleton from "../ui/Skeleton.jsx";
import JobScreeningPanel from "./JobScreeningPanel.jsx";
import ScreeningResultsPanel from "./ScreeningResultsPanel.jsx";

function safeReadStaleFlag(jobId) {
  try {
    return isScoringStale(jobId);
  } catch {
    return false;
  }
}

function safeClearStaleFlag(jobId) {
  try {
    clearScoringStale(jobId);
  } catch {
    // Ignore restricted browser storage environments.
  }
}

export default function JobScreeningSection({
  job,
  resumes = [],
  resumesLoaded = false,
  mutationVersion = 0,
  orgContext,
  onInspectResume,
}) {
  const { activeOrganizationId, isActiveOrgSuspended } = orgContext;
  const writable = canWriteJobs(orgContext);

  const [reloadToken, setReloadToken] = useState(0);
  const scopeKey = `${activeOrganizationId ?? "none"}:${job.id}`;
  const fetchKey = `${scopeKey}:${job.updated_at ?? ""}:${mutationVersion}:${reloadToken}`;
  const [latestState, setLatestState] = useState({
    scopeKey: null,
    key: null,
    run: null,
    serverStaleNotice: "",
    error: "",
  });

  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState("");
  const [runSuccessNotice, setRunSuccessNotice] = useState("");
  const [selectedIds, setSelectedIds] = useState(() => new Set());
  const [localStaleRevision, setLocalStaleRevision] = useState(0);

  const runningRef = useRef(false);
  const mutationVersionRef = useRef(mutationVersion);
  const scoringAbortRef = useRef(null);

  useEffect(() => {
    mutationVersionRef.current = mutationVersion;
  }, [mutationVersion]);

  useEffect(() => {
    return () => {
      scoringAbortRef.current?.abort();
      scoringAbortRef.current = null;
      runningRef.current = false;
    };
  }, [scopeKey]);

  const isSameScope = latestState.scopeKey === scopeKey;
  const loadingLatest = !isSameScope;
  const syncingLatest = isSameScope && latestState.key !== fetchKey;
  const run = isSameScope ? latestState.run : null;
  const serverStaleNotice = isSameScope ? latestState.serverStaleNotice : "";
  const loadError = isSameScope ? latestState.error : "";

  useEffect(() => {
    if (!activeOrganizationId || !job?.id) return undefined;
    let cancelled = false;

    getLatestScoringRun(job.id)
      .then((data) => {
        if (cancelled) return;
        setLatestState({
          scopeKey,
          key: fetchKey,
          run: data,
          serverStaleNotice: "",
          error: "",
        });
        setSelectedIds((prev) => pruneShortlistSelection(prev, data?.results));
      })
      .catch((error) => {
        if (cancelled) return;
        const classified = classifyLatestRunError(error);
        if (classified.kind === "no_run") {
          setLatestState({
            scopeKey,
            key: fetchKey,
            run: null,
            serverStaleNotice: "",
            error: "",
          });
          setSelectedIds(new Set());
          return;
        }
        if (classified.kind === "stale") {
          setLatestState({
            scopeKey,
            key: fetchKey,
            run: null,
            serverStaleNotice: classified.staleNotice,
            error: "",
          });
          setSelectedIds(new Set());
          return;
        }
        setLatestState({
          scopeKey,
          key: fetchKey,
          run: null,
          serverStaleNotice: "",
          error: classified.message,
        });
      });

    return () => {
      cancelled = true;
    };
  }, [activeOrganizationId, job?.id, scopeKey, fetchKey]);

  const eligibleResumes = useMemo(() => getEligibleResumes(resumes), [resumes]);

  const reviewedByResumeId = useMemo(() => {
    const map = new Map();
    for (const resume of resumes) {
      if (resume?.id == null) continue;
      const parsed = parseResumeDataSafe(resume.parsed_data);
      map.set(resume.id, parsed.skills_reviewed);
    }
    return map;
  }, [resumes]);

  // Re-evaluate local stale flag whenever job changes, a resume mutates, or a run completes.
  const localStaleFlag = useMemo(() => {
    void mutationVersion;
    void localStaleRevision;
    return safeReadStaleFlag(job.id);
  }, [job.id, mutationVersion, localStaleRevision]);

  const staleness = useMemo(
    () =>
      resolveScoringStaleness({
        run,
        completedResumeCount: resumesLoaded ? eligibleResumes.length : 0,
        serverStaleNotice,
        localStaleFlag,
      }),
    [run, resumesLoaded, eligibleResumes.length, serverStaleNotice, localStaleFlag],
  );

  const handleRunScreening = useCallback(async () => {
    if (!writable || runningRef.current || eligibleResumes.length === 0) return;

    const runStartMutationVersion = mutationVersionRef.current;
    scoringAbortRef.current?.abort();
    const controller = new AbortController();
    scoringAbortRef.current = controller;
    runningRef.current = true;
    setRunning(true);
    setRunError("");
    setRunSuccessNotice("");

    try {
      const createdRun = await createScoringRun(job.id, undefined, {
        signal: controller.signal,
      });
      if (controller.signal.aborted) return;
      const newerMutationOccurred = mutationVersionRef.current !== runStartMutationVersion;

      // Never clear stale state if a newer job/resume mutation happened while scoring ran.
      if (!newerMutationOccurred) {
        safeClearStaleFlag(job.id);
        setLocalStaleRevision((rev) => rev + 1);
      }

      setLatestState({
        scopeKey,
        key: fetchKey,
        run: createdRun,
        serverStaleNotice: "",
        error: "",
      });
      setSelectedIds((prev) => pruneShortlistSelection(prev, createdRun?.results));
      const scoredCount = Array.isArray(createdRun?.results) ? createdRun.results.length : 0;
      setRunSuccessNotice(
        newerMutationOccurred
          ? `Run #${createdRun.id} scored ${scoredCount} resume(s), but newer resume changes were detected while scoring ran. Re-run screening to include the latest updates.`
          : `Run #${createdRun.id} scored ${scoredCount} completed ${scoredCount === 1 ? "resume" : "resumes"} using ${createdRun.method}.`,
      );
    } catch (error) {
      if (
        controller.signal.aborted
        || error?.name === "AbortError"
        || error?.name === "CanceledError"
      ) {
        return;
      }
      const parsed = extractApiError(
        error,
        "Unable to run candidate screening right now. Please try again.",
      );
      setRunError(parsed.message);
    } finally {
      if (scoringAbortRef.current === controller) {
        scoringAbortRef.current = null;
        runningRef.current = false;
        setRunning(false);
      }
    }
  }, [writable, eligibleResumes.length, job.id, scopeKey, fetchKey]);

  const handleToggleSelect = useCallback((resumeId) => {
    setSelectedIds((prev) => toggleShortlistSelection(prev, resumeId));
  }, []);

  const handleSelectMany = useCallback((resumeIds, select) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      for (const id of resumeIds) {
        if (select) {
          next.add(id);
        } else {
          next.delete(id);
        }
      }
      return next;
    });
  }, []);

  const handleClearSelection = useCallback(() => {
    setSelectedIds(new Set());
  }, []);

  return (
    <section className="space-y-5" aria-labelledby="job-screening-section-heading">
      <div className="sr-only">
        <h2 id="job-screening-section-heading">Candidate screening &amp; ranking</h2>
      </div>

      <JobScreeningPanel
        jobTitle={job.title}
        resumesLoaded={resumesLoaded}
        totalResumesCount={resumes.length}
        eligibleResumesCount={eligibleResumes.length}
        canRunScreening={writable}
        isSuspended={isActiveOrgSuspended}
        hasExistingRun={Boolean(run)}
        staleness={staleness}
        running={running}
        syncing={syncingLatest}
        runError={runError}
        runSuccessNotice={runSuccessNotice}
        activeMethod={run?.method || SUPPORTED_SCORING_METHOD}
        activeWeights={run?.weights || HYBRID_V2_DEFAULT_WEIGHTS}
        onRunScreening={handleRunScreening}
        onDismissError={() => setRunError("")}
        onDismissSuccess={() => setRunSuccessNotice("")}
      />

      {loadingLatest ? (
        <div className="surface-card p-5 space-y-3">
          <Skeleton className="h-4 w-44" label="Loading latest screening results" />
          <Skeleton className="h-10 w-full" />
          <Skeleton className="h-10 w-full" />
        </div>
      ) : loadError ? (
        <GlobalNoticeBanner
          variant="error"
          title="Unable to load latest screening run"
          message={loadError}
          action={
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => setReloadToken((token) => token + 1)}
            >
              <FiRefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              Retry
            </Button>
          }
        />
      ) : run ? (
        <ScreeningResultsPanel
          jobId={job.id}
          jobTitle={job.title}
          run={run}
          isStale={staleness.isStale}
          reviewedByResumeId={resumesLoaded ? reviewedByResumeId : null}
          selectedIds={selectedIds}
          onToggleSelect={handleToggleSelect}
          onSelectMany={handleSelectMany}
          onClearSelection={handleClearSelection}
          onInspectResume={onInspectResume}
        />
      ) : (
        <EmptyState
          icon={FiCpu}
          rivePreset="empty-screening"
          title={
            staleness.isStale
              ? "Previous screening results are out of date"
              : "No screening run yet"
          }
          description={
            staleness.isStale
              ? "Job requirements or resume records changed since the last run. Start a fresh screening run to generate up-to-date candidate rankings."
              : "Run AI candidate screening once completed resumes are available to view ranked scores, matched skills, and shortlist export options."
          }
        />
      )}
    </section>
  );
}
