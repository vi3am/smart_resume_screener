import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { LuCpu, LuRefreshCw } from "react-icons/lu";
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

function getShortlistStorageKey(orgId, jobId, runId) {
  return `srs:shortlist:${orgId ?? "none"}:${jobId ?? "none"}:${runId ?? "latest"}`;
}

function safeReadShortlist(storageKey) {
  try {
    const raw = window.sessionStorage.getItem(storageKey);
    if (!raw) return new Set();
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? new Set(parsed) : new Set();
  } catch {
    return new Set();
  }
}

function safeWriteShortlist(storageKey, idSet) {
  try {
    const arr = Array.from(idSet);
    if (arr.length === 0) {
      window.sessionStorage.removeItem(storageKey);
    } else {
      window.sessionStorage.setItem(storageKey, JSON.stringify(arr));
    }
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
  inspectedResumeId = null,
  isActive = true,
  onDecisionUpdated,
  onInspectResume,
  dockedInspector = null,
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
  const [scoringPhase, setScoringPhase] = useState(null);
  const [scoringStartedAt, setScoringStartedAt] = useState(null);
  const [runErrorState, setRunErrorState] = useState({ scopeKey: null, message: "" });
  const [runSuccessState, setRunSuccessState] = useState({ scopeKey: null, message: "" });
  const [runCancelledState, setRunCancelledState] = useState({ scopeKey: null, message: "" });
  const [selectedIds, setSelectedIds] = useState(() => new Set());
  const [localStaleRevision, setLocalStaleRevision] = useState(0);

  const runError = runErrorState.scopeKey === scopeKey ? runErrorState.message : "";
  const runSuccessNotice = runSuccessState.scopeKey === scopeKey ? runSuccessState.message : "";
  const runCancelledNotice = runCancelledState.scopeKey === scopeKey ? runCancelledState.message : "";
  const setRunError = useCallback(
    (message) => setRunErrorState({ scopeKey, message }),
    [scopeKey],
  );
  const setRunSuccessNotice = useCallback(
    (message) => setRunSuccessState({ scopeKey, message }),
    [scopeKey],
  );
  const setRunCancelledNotice = useCallback(
    (message) => setRunCancelledState({ scopeKey, message }),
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
  const shortlistStorageKey = getShortlistStorageKey(
    activeOrganizationId,
    job?.id,
    displayedRun?.id ?? "latest",
  );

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
        const restored = safeReadShortlist(
          getShortlistStorageKey(activeOrganizationId, job?.id, data?.id ?? "latest"),
        );
        setSelectedIds((prev) =>
          pruneShortlistSelection(prev.size > 0 ? prev : restored, data?.results),
        );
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
    setScoringPhase("submitting");
    setScoringStartedAt(Date.now());
    setRunError("");
    setRunSuccessNotice("");
    setRunCancelledNotice("");

    try {
      const createdRun = await createScoringRun(job.id, undefined, {
        weights: draftWeights,
        signal: controller.signal,
        onStatusChange: (status) => {
          if (!controller.signal.aborted) {
            setScoringPhase(status);
          }
        },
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
        setScoringPhase(null);
        setScoringStartedAt(null);
      }
    }
  }, [writable, eligibleResumes.length, job.id, scopeKey, fetchKey, draftWeights, setRunError, setRunSuccessNotice, setRunCancelledNotice]);

  const handleCancelScoring = useCallback(() => {
    if (!scoringAbortRef.current) return;
    scoringAbortRef.current.abort();
    scoringAbortRef.current = null;
    runningRef.current = false;
    setRunning(false);
    setScoringPhase(null);
    setScoringStartedAt(null);
    setRunCancelledNotice(
      "Stopped waiting for live updates. If scoring was already queued on the server, refresh shortly to check for completed results.",
    );
  }, [setRunCancelledNotice]);

  const handleSelectHistoryRun = useCallback(
    async (nextRunId) => {
      const reqSeq = ++historyRequestSeqRef.current;
      historyAbortRef.current?.abort();
      historyAbortRef.current = null;

      if (!nextRunId || Number(nextRunId) === run?.id) {
        setSelectedHistoryState({ scopeKey, runId: null, run: null });
        const restored = safeReadShortlist(
          getShortlistStorageKey(activeOrganizationId, job?.id, run?.id ?? "latest"),
        );
        setSelectedIds(pruneShortlistSelection(restored, run?.results));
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
        const restored = safeReadShortlist(
          getShortlistStorageKey(activeOrganizationId, job?.id, fetched.id ?? "latest"),
        );
        setSelectedIds(pruneShortlistSelection(restored, fetched?.results));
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
    [activeOrganizationId, job, run?.id, run?.results, scopeKey, setRunError],
  );

  const handleToggleSelect = useCallback(
    (resumeId) => {
      setSelectedIds((prev) => {
        const next = toggleShortlistSelection(prev, resumeId);
        if (displayedRun?.id) {
          safeWriteShortlist(shortlistStorageKey, next);
        }
        return next;
      });
    },
    [displayedRun?.id, shortlistStorageKey],
  );

  const handleSelectMany = useCallback(
    (resumeIds, select) => {
      setSelectedIds((prev) => {
        const next = new Set(prev);
        for (const id of resumeIds) {
          if (select) {
            next.add(id);
          } else {
            next.delete(id);
          }
        }
        if (displayedRun?.id) {
          safeWriteShortlist(shortlistStorageKey, next);
        }
        return next;
      });
    },
    [displayedRun?.id, shortlistStorageKey],
  );

  const handleClearSelection = useCallback(() => {
    const next = new Set();
    setSelectedIds(next);
    if (displayedRun?.id) {
      safeWriteShortlist(shortlistStorageKey, next);
    }
  }, [displayedRun?.id, shortlistStorageKey]);

  return (
    <section className="space-y-6" aria-labelledby="job-screening-section-heading">
      <div className="sr-only">
        <h2 id="job-screening-section-heading">Candidate screening &amp; ranking</h2>
      </div>

      <div className="relative z-10">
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
        scoringPhase={scoringPhase}
        scoringStartedAt={scoringStartedAt}
        syncing={syncingLatest}
        runError={runError}
        runSuccessNotice={runSuccessNotice}
        runCancelledNotice={runCancelledNotice}
        activeMethod={displayedRun?.method || SUPPORTED_SCORING_METHOD}
        activeWeights={displayedRun?.weights || HYBRID_V2_DEFAULT_WEIGHTS}
        draftWeights={draftWeights}
        onChangeDraftWeights={setDraftWeights}
        onRunScreening={handleRunScreening}
        onCancelScoring={handleCancelScoring}
        onDismissError={() => setRunError("")}
        onDismissSuccess={() => setRunSuccessNotice("")}
        onDismissCancelled={() => setRunCancelledNotice("")}
        />
      </div>

      {loadingLatest ? (
        <div className="surface-card p-6 space-y-3.5">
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
              <LuRefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              Retry
            </Button>
          }
        />
      ) : displayedRun ? (
        <div className={dockedInspector ? "xl:grid xl:grid-cols-12 xl:items-start xl:gap-6" : ""}>
          <div className={dockedInspector ? "xl:col-span-7 min-w-0" : "min-w-0"}>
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
              inspectedResumeId={inspectedResumeId}
              isActive={isActive}
              hasDockedInspector={Boolean(dockedInspector)}
              orgContext={orgContext}
              onDecisionUpdated={onDecisionUpdated}
              selectedIds={selectedIds}
              onToggleSelect={handleToggleSelect}
              onSelectMany={handleSelectMany}
              onClearSelection={handleClearSelection}
              onInspectResume={onInspectResume}
            />
          </div>
          {dockedInspector && (
            <div className="hidden xl:block xl:col-span-5 xl:sticky xl:top-[var(--scroll-offset-top)] min-w-0">
              {dockedInspector}
            </div>
          )}
        </div>
      ) : (
        <EmptyState
          icon={LuCpu}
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
