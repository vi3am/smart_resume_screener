import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { FiCpu, FiRefreshCw } from "react-icons/fi";
import { extractApiError } from "../../api/errorMessage.js";
import {
  createScoringRun,
  getLatestScoringRun,
  getScoringRun,
  listScoringRuns,
} from "../../api/scoringApi.js";
import { parseResumeDataSafe } from "../../utils/resumeDomain.js";
import { canWriteJobs } from "../../utils/rolePermissions.js";
import { getStaleRunNotice } from "../../utils/scoringRun.js";
import { clearScoringStale, isScoringStale } from "../../utils/scoringState.js";
import {
  HYBRID_V2_DEFAULT_WEIGHTS,
  SUPPORTED_SCORING_METHOD,
  classifyLatestRunError,
  getEligibleResumes,
  pruneShortlistSelection,
  resolveDisplayedRunFreshness,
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
  decisionsByResumeId = null,
  onDecisionUpdated,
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
  const [runHistoryState, setRunHistoryState] = useState({
    scopeKey: null,
    items: [],
  });
  const [selectedHistoryState, setSelectedHistoryState] = useState({
    scopeKey: null,
    runId: null,
    run: null,
  });

  const [draftWeights, setDraftWeights] = useState(HYBRID_V2_DEFAULT_WEIGHTS);
  const [running, setRunning] = useState(false);
  const [runErrorState, setRunErrorState] = useState({ scopeKey: null, message: "" });
  const [runSuccessState, setRunSuccessState] = useState({ scopeKey: null, message: "" });
  const [selectedIds, setSelectedIds] = useState(() => new Set());
  const [localStaleRevision, setLocalStaleRevision] = useState(0);

  const runError = runErrorState.scopeKey === scopeKey ? runErrorState.message : "";
  const runSuccessNotice = runSuccessState.scopeKey === scopeKey ? runSuccessState.message : "";
  const setRunError = useCallback(
    (message) => setRunErrorState({ scopeKey, message }),
    [scopeKey],
  );
  const setRunSuccessNotice = useCallback(
    (message) => setRunSuccessState({ scopeKey, message }),
    [scopeKey],
  );

  const runningRef = useRef(false);
  const mutationVersionRef = useRef(mutationVersion);
  const scoringAbortRef = useRef(null);
  const historyAbortRef = useRef(null);
  const historyRequestSeqRef = useRef(0);

  useEffect(() => {
    mutationVersionRef.current = mutationVersion;
  }, [mutationVersion]);

  useEffect(() => {
    return () => {
      scoringAbortRef.current?.abort();
      scoringAbortRef.current = null;
      historyAbortRef.current?.abort();
      historyAbortRef.current = null;
      historyRequestSeqRef.current += 1;
      runningRef.current = false;
    };
  }, [scopeKey]);

  const isSameScope = latestState.scopeKey === scopeKey;
  const loadingLatest = !isSameScope;
  const syncingLatest = isSameScope && latestState.key !== fetchKey;
  const run = isSameScope ? latestState.run : null;
  const serverStaleNotice = isSameScope ? latestState.serverStaleNotice : "";
  const loadError = isSameScope ? latestState.error : "";
  const runHistory = runHistoryState.scopeKey === scopeKey ? runHistoryState.items : [];
  const selectedHistoryRun =
    selectedHistoryState.scopeKey === scopeKey ? selectedHistoryState.run : null;
  const displayedRun = selectedHistoryRun || run;

  useEffect(() => {
    if (!activeOrganizationId || !job?.id) return undefined;
    let cancelled = false;

    getLatestScoringRun(job.id, undefined, { includeStale: true })
      .then((data) => {
        if (cancelled) return;
        const staleMsg = data?.is_stale
          ? (getStaleRunNotice(data.stale_reason) || data.stale_reason || "Job or candidate data changed. Run scoring again to refresh the ranking.")
          : "";
        setLatestState({
          scopeKey,
          key: fetchKey,
          run: data,
          serverStaleNotice: staleMsg,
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

    listScoringRuns(job.id, { limit: 20 })
      .then((history) => {
        if (cancelled) return;
        setRunHistoryState({ scopeKey, items: history });
      })
      .catch(() => {
        if (cancelled) return;
        setRunHistoryState((prev) => (prev.scopeKey === scopeKey ? prev : { scopeKey, items: [] }));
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

  const displayedFreshness = useMemo(
    () =>
      resolveDisplayedRunFreshness({
        displayedRun,
        latestRun: run,
        latestStaleness: staleness,
      }),
    [displayedRun, run, staleness],
  );

  const handleRunScreening = useCallback(async () => {
    if (!writable || runningRef.current || eligibleResumes.length === 0) return;

    const runStartMutationVersion = mutationVersionRef.current;
    scoringAbortRef.current?.abort();
    historyAbortRef.current?.abort();
    historyAbortRef.current = null;
    historyRequestSeqRef.current += 1;
    const controller = new AbortController();
    scoringAbortRef.current = controller;
    runningRef.current = true;
    setRunning(true);
    setRunError("");
    setRunSuccessNotice("");

    try {
      const createdRun = await createScoringRun(job.id, undefined, {
        weights: draftWeights,
        signal: controller.signal,
      });
      if (controller.signal.aborted) return;
      const newerMutationOccurred = mutationVersionRef.current !== runStartMutationVersion;
      const serverReportedStale = Boolean(createdRun?.is_stale);
      const createdStaleNotice = serverReportedStale
        ? (getStaleRunNotice(createdRun.stale_reason)
          || createdRun.stale_reason
          || "Job requirements or resume data changed while scoring ran. Run screening again to refresh rankings.")
        : "";

      // Never clear stale state if a newer job/resume mutation happened while scoring ran.
      if (!newerMutationOccurred && !serverReportedStale) {
        safeClearStaleFlag(job.id);
        setLocalStaleRevision((rev) => rev + 1);
      }

      setLatestState({
        scopeKey,
        key: fetchKey,
        run: createdRun,
        serverStaleNotice: createdStaleNotice,
        error: "",
      });
      setSelectedHistoryState({ scopeKey, runId: null, run: null });
      listScoringRuns(job.id, { limit: 20 })
        .then((history) => {
          setRunHistoryState({ scopeKey, items: history });
        })
        .catch(() => {});
      setSelectedIds((prev) => pruneShortlistSelection(prev, createdRun?.results));
      const scoredCount = Array.isArray(createdRun?.results) ? createdRun.results.length : 0;
      setRunSuccessNotice(
        newerMutationOccurred || serverReportedStale
          ? `Run #${createdRun.id} scored ${scoredCount} resume(s), but newer job or resume changes were detected while scoring ran. Re-run screening to include the latest updates.`
          : `Run #${createdRun.id} scored ${scoredCount} completed ${scoredCount === 1 ? "resume" : "resumes"} using ${createdRun.method}.`,
      );
    } catch (error) {
      if (
        controller.signal.aborted
        || error?.name === "AbortError"
        || error?.name === "CanceledError"
        || error?.code === "ERR_CANCELED"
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
  }, [writable, eligibleResumes.length, job.id, scopeKey, fetchKey, draftWeights, setRunError, setRunSuccessNotice]);

  const handleSelectHistoryRun = useCallback(
    async (nextRunId) => {
      const reqSeq = ++historyRequestSeqRef.current;
      historyAbortRef.current?.abort();
      historyAbortRef.current = null;

      if (!nextRunId || Number(nextRunId) === run?.id) {
        setSelectedHistoryState({ scopeKey, runId: null, run: null });
        setSelectedIds((prev) => pruneShortlistSelection(prev, run?.results));
        return;
      }

      const controller = new AbortController();
      historyAbortRef.current = controller;
      try {
        const fetched = await getScoringRun(job.id, nextRunId, undefined, {
          signal: controller.signal,
        });
        if (controller.signal.aborted || reqSeq !== historyRequestSeqRef.current) {
          return;
        }
        setSelectedHistoryState({ scopeKey, runId: fetched.id, run: fetched });
        setSelectedIds((prev) => pruneShortlistSelection(prev, fetched?.results));
      } catch (error) {
        if (
          controller.signal.aborted
          || reqSeq !== historyRequestSeqRef.current
          || error?.name === "AbortError"
          || error?.name === "CanceledError"
          || error?.code === "ERR_CANCELED"
        ) {
          return;
        }
        const parsed = extractApiError(error, "Unable to load selected scoring run.");
        setRunError(parsed.message);
      } finally {
        if (historyAbortRef.current === controller) {
          historyAbortRef.current = null;
        }
      }
    },
    [job.id, run?.id, run?.results, scopeKey, setRunError],
  );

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
        isViewingHistorical={displayedFreshness.isHistorical}
        staleness={displayedFreshness}
        running={running}
        syncing={syncingLatest}
        runError={runError}
        runSuccessNotice={runSuccessNotice}
        activeMethod={displayedRun?.method || SUPPORTED_SCORING_METHOD}
        activeWeights={displayedRun?.weights || HYBRID_V2_DEFAULT_WEIGHTS}
        draftWeights={draftWeights}
        onChangeDraftWeights={setDraftWeights}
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
      ) : displayedRun ? (
        <ScreeningResultsPanel
          jobId={job.id}
          jobTitle={job.title}
          run={displayedRun}
          isStale={displayedFreshness.isStale}
          isViewingHistorical={displayedFreshness.isHistorical}
          runHistory={runHistory}
          selectedRunId={displayedRun.id}
          onSelectRunId={handleSelectHistoryRun}
          reviewedByResumeId={resumesLoaded ? reviewedByResumeId : null}
          decisionsByResumeId={decisionsByResumeId}
          orgContext={orgContext}
          onDecisionUpdated={onDecisionUpdated}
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
