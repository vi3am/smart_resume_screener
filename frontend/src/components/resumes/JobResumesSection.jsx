import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { listJobBatches } from "../../api/batchesApi.js";
import { extractApiError } from "../../api/errorMessage.js";
import { deleteAllResumes, deleteResume, listResumes } from "../../api/resumesApi.js";
import { useJobResumesLiveSync } from "../../hooks/useJobResumesLiveSync.js";
import {
  detectResumeStatusTransitions,
  formatResumeTransitionMessages,
  hasInFlightJobWork,
  upsertResumeItem,
} from "../../utils/resumeLiveSync.js";
import { canWriteJobs } from "../../utils/rolePermissions.js";
import { markScoringStale } from "../../utils/scoringState.js";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import Button from "../ui/Button.jsx";
import ConfirmDialog from "../ui/ConfirmDialog.jsx";
import BatchMonitorDrawer from "./BatchMonitorDrawer.jsx";
import JobResumesTable from "./JobResumesTable.jsx";
import ResumeDetailDrawer from "./ResumeDetailDrawer.jsx";
import ResumeUploadDropzone from "./ResumeUploadDropzone.jsx";

const EMPTY_RESUMES = [];
const EMPTY_BATCHES = [];

export default function JobResumesSection({
  jobId,
  orgContext,
  hidden = false,
  suppressOverlayDrawer = false,
  selectedResumeId: controlledSelectedResumeId,
  selectedScreeningResult = null,
  selectedScreeningWeights = null,
  selectedInitialTab = "overview",
  decisionsByResumeId = null,
  onDecisionUpdated,
  onSelectResumeId,
  onResumesLoaded,
  onResumeMutated,
}) {
  const { activeOrganizationId } = orgContext;
  const writable = canWriteJobs(orgContext);

  const [refreshToken, setRefreshToken] = useState(0);
  const fetchKey = `${activeOrganizationId ?? "none"}:${jobId}:${refreshToken}`;
  const [resumesState, setResumesState] = useState({
    loadedOnce: false,
    key: null,
    items: EMPTY_RESUMES,
    error: "",
  });

  const [internalSelectedResumeId, setInternalSelectedResumeId] = useState(null);
  const selectedResumeId = onSelectResumeId
    ? controlledSelectedResumeId
    : internalSelectedResumeId;
  const setSelectedResumeId = useCallback(
    (nextId) => {
      if (onSelectResumeId) {
        onSelectResumeId(nextId);
      } else {
        setInternalSelectedResumeId(nextId);
      }
    },
    [onSelectResumeId],
  );
  const [resumeNotice, setResumeNotice] = useState("");
  const [refreshAnnouncement, setRefreshAnnouncement] = useState("");

  const [resumeToDelete, setResumeToDelete] = useState(null);
  const [deletingResume, setDeletingResume] = useState(false);
  const [deleteResumeError, setDeleteResumeError] = useState("");
  const deletingRef = useRef(false);

  const [deleteAllDialogOpen, setDeleteAllDialogOpen] = useState(false);
  const [deletingAllResumes, setDeletingAllResumes] = useState(false);
  const [deleteAllError, setDeleteAllError] = useState("");
  const deletingAllRef = useRef(false);

  // Batch monitoring state (job-scoped GET /jobs/{jobId}/resumes/batches)
  const [batchesRefreshToken, setBatchesRefreshToken] = useState(0);
  const batchesFetchKey = `${activeOrganizationId ?? "none"}:${jobId}:${batchesRefreshToken}`;
  const [batchesState, setBatchesState] = useState({
    loadedOnce: false,
    key: null,
    items: EMPTY_BATCHES,
    error: "",
  });
  const [deletedResumeIds, setDeletedResumeIds] = useState(() => new Set());
  const [deletedBatchIds, setDeletedBatchIds] = useState(() => new Set());
  const [clearUploadToken, setClearUploadToken] = useState(0);
  const [batchDrawerOpen, setBatchDrawerOpen] = useState(false);
  const [activeBatchId, setActiveBatchId] = useState(null);

  const isFirstLoad = !resumesState.loadedOnce;
  const isRefreshing = resumesState.loadedOnce && resumesState.key !== fetchKey;
  const resumes = resumesState.items;
  const loadError = resumesState.error;

  const batches = batchesState.items;

  const resumesRef = useRef(resumes);
  useEffect(() => {
    resumesRef.current = resumes;
  }, [resumes]);

  const batchesRef = useRef(batches);
  useEffect(() => {
    batchesRef.current = batches;
  }, [batches]);

  const hasInFlight = useMemo(
    () => hasInFlightJobWork({ resumes, batches }),
    [resumes, batches],
  );

  useEffect(() => {
    if (!activeOrganizationId || !jobId) return undefined;
    let cancelled = false;

    listResumes(jobId)
      .then((data) => {
        if (cancelled) return;
        setResumesState({
          loadedOnce: true,
          key: fetchKey,
          items: data,
          error: "",
        });
        onResumesLoaded?.(data);
        if (refreshToken > 0) {
          setRefreshAnnouncement(
            `Resume list updated. ${data.length} ${data.length === 1 ? "resume" : "resumes"} loaded.`,
          );
        }
      })
      .catch((error) => {
        if (cancelled) return;
        const parsed = extractApiError(
          error,
          "Unable to load resumes for this job posting.",
        );
        setResumesState((prev) => ({
          loadedOnce: true,
          key: fetchKey,
          items: prev.items,
          error: parsed.message,
        }));
      });

    return () => {
      cancelled = true;
    };
  }, [activeOrganizationId, jobId, fetchKey, refreshToken, onResumesLoaded]);

  useEffect(() => {
    if (!activeOrganizationId || !jobId) return undefined;
    let cancelled = false;

    listJobBatches(jobId, { limit: 10 })
      .then((data) => {
        if (cancelled) return;
        setBatchesState({
          loadedOnce: true,
          key: batchesFetchKey,
          items: data,
          error: "",
        });
      })
      .catch((error) => {
        if (cancelled) return;
        const parsed = extractApiError(
          error,
          "Unable to load upload batches for this job.",
        );
        setBatchesState((prev) => ({
          loadedOnce: true,
          key: batchesFetchKey,
          items: prev.items,
          error: parsed.message,
        }));
      });

    return () => {
      cancelled = true;
    };
  }, [activeOrganizationId, jobId, batchesFetchKey]);

  const triggerRefresh = useCallback(() => {
    setRefreshToken((token) => token + 1);
  }, []);

  const triggerBatchesRefresh = useCallback(() => {
    setBatchesRefreshToken((token) => token + 1);
  }, []);

  const handleLiveSyncData = useCallback(
    (snapshot) => {
      const nextResumes = Array.isArray(snapshot?.resumes) ? snapshot.resumes : [];
      const nextBatches = Array.isArray(snapshot?.batches) ? snapshot.batches : [];
      const transitions = detectResumeStatusTransitions(resumesRef.current, nextResumes);

      setResumesState((prev) => ({
        loadedOnce: true,
        key: prev.key ?? fetchKey,
        items: nextResumes,
        error: "",
      }));
      setBatchesState((prev) => ({
        loadedOnce: true,
        key: prev.key ?? batchesFetchKey,
        items: nextBatches,
        error: "",
      }));
      onResumesLoaded?.(nextResumes);

      const feedback = formatResumeTransitionMessages(transitions);
      if (transitions.newlyDone > 0) {
        markScoringStale(jobId);
        onResumeMutated?.();
        toast.success(feedback.doneMessage);
      }
      if (transitions.newlyFailed > 0) {
        toast.error(feedback.failedMessage);
      }
      if (feedback.announcement) {
        setRefreshAnnouncement(feedback.announcement);
      }
    },
    [batchesFetchKey, fetchKey, jobId, onResumeMutated, onResumesLoaded],
  );

  const {
    isLiveSyncing,
    syncError,
    pausedOnError,
    syncNow,
    invalidateInFlight,
  } = useJobResumesLiveSync({
    enabled: Boolean(activeOrganizationId && jobId),
    jobId,
    activeOrganizationId,
    hasInFlight,
    onSyncData: handleLiveSyncData,
  });

  const handleManualRefresh = useCallback(() => {
    triggerRefresh();
    if (pausedOnError) {
      void syncNow();
    }
  }, [pausedOnError, syncNow, triggerRefresh]);

  const handleBatchUpdated = useCallback((updatedBatch) => {
    if (!updatedBatch?.batch_id) return;
    invalidateInFlight();
    setBatchesState((prev) => {
      const exists = prev.items.some((item) => item.batch_id === updatedBatch.batch_id);
      return {
        ...prev,
        items: exists
          ? prev.items.map((item) =>
              item.batch_id === updatedBatch.batch_id ? updatedBatch : item,
            )
          : [updatedBatch, ...prev.items],
      };
    });
  }, [invalidateInFlight]);

  const handleUploaded = useCallback(
    (payload) => {
      invalidateInFlight();
      if (payload?.resume?.id != null) {
        const nextItems = upsertResumeItem(resumesRef.current, payload.resume);
        resumesRef.current = nextItems;
        setResumesState((prev) => ({
          loadedOnce: true,
          key: prev.key ?? fetchKey,
          items: nextItems,
          error: "",
        }));
        onResumesLoaded?.(nextItems);
      }
      if (payload?.batch?.batch_id) {
        handleBatchUpdated(payload.batch);
      }
      onResumeMutated?.();
      triggerRefresh();
      triggerBatchesRefresh();
    },
    [
      fetchKey,
      handleBatchUpdated,
      invalidateInFlight,
      onResumeMutated,
      onResumesLoaded,
      triggerRefresh,
      triggerBatchesRefresh,
    ],
  );

  const selectedResume = useMemo(
    () => resumes.find((item) => item.id === selectedResumeId) ?? null,
    [resumes, selectedResumeId],
  );

  const handleResumeUpdated = useCallback(
    (updatedResume) => {
      invalidateInFlight();
      if (updatedResume?.id != null) {
        const nextItems = resumesRef.current.map((item) =>
          item.id === updatedResume.id ? updatedResume : item,
        );
        resumesRef.current = nextItems;
        setResumesState((prev) => ({
          loadedOnce: true,
          key: prev.key ?? fetchKey,
          items: nextItems,
          error: "",
        }));
        onResumesLoaded?.(nextItems);
      }
      onResumeMutated?.();
      triggerRefresh();
    },
    [fetchKey, invalidateInFlight, onResumeMutated, onResumesLoaded, triggerRefresh],
  );

  const handleRequestDelete = useCallback(
    (resume) => {
      setSelectedResumeId(null);
      setDeleteResumeError("");
      setResumeToDelete(resume);
    },
    [setSelectedResumeId],
  );

  const handleRequestDeleteAll = useCallback(() => {
    setSelectedResumeId(null);
    setDeleteAllError("");
    setDeleteAllDialogOpen(true);
  }, [setSelectedResumeId]);

  async function handleConfirmDeleteAllResumes() {
    if (!writable || deletingAllRef.current || deletingRef.current || resumesRef.current.length === 0) {
      return;
    }

    deletingAllRef.current = true;
    setDeletingAllResumes(true);
    setDeleteAllError("");

    const previousResumes = resumesRef.current;
    const previousBatches = batchesRef.current;

    try {
      const result = await deleteAllResumes(jobId);
      invalidateInFlight();
      markScoringStale(jobId);
      setDeleteAllDialogOpen(false);
      setBatchDrawerOpen(false);
      setActiveBatchId(null);
      setClearUploadToken((token) => token + 1);
      setDeletedResumeIds((prev) => {
        const next = new Set(prev);
        for (const item of previousResumes) {
          if (item?.id != null) next.add(item.id);
        }
        return next;
      });
      setDeletedBatchIds((prev) => {
        const next = new Set(prev);
        for (const batch of previousBatches) {
          if (batch?.batch_id) next.add(batch.batch_id);
        }
        return next;
      });
      resumesRef.current = [];
      batchesRef.current = [];
      setResumesState((prev) => ({
        loadedOnce: true,
        key: prev.key ?? fetchKey,
        items: [],
        error: "",
      }));
      setBatchesState((prev) => ({
        loadedOnce: true,
        key: prev.key ?? batchesFetchKey,
        items: [],
        error: "",
      }));
      onResumesLoaded?.([]);
      const deletedCount =
        typeof result?.deleted_count === "number" ? result.deleted_count : previousResumes.length;
      const summary = `Deleted ${deletedCount} ${deletedCount === 1 ? "resume" : "resumes"} from this job posting.`;
      setResumeNotice(summary);
      toast.success(summary);
      onResumeMutated?.();
      triggerRefresh();
      triggerBatchesRefresh();
    } catch (error) {
      const parsed = extractApiError(
        error,
        "Unable to delete all resumes right now.",
      );
      setDeleteAllError(parsed.message);
    } finally {
      deletingAllRef.current = false;
      setDeletingAllResumes(false);
    }
  }

  async function handleConfirmDeleteResume() {
    if (!resumeToDelete || !writable || deletingRef.current) return;

    deletingRef.current = true;
    setDeletingResume(true);
    setDeleteResumeError("");

    const target = resumeToDelete;

    try {
      await deleteResume(jobId, target.id);
      invalidateInFlight();
      markScoringStale(jobId);
      setResumeToDelete(null);
      setDeletedResumeIds((prev) => {
        const next = new Set(prev);
        next.add(target.id);
        return next;
      });
      const nextItems = resumesRef.current.filter((item) => item.id !== target.id);
      resumesRef.current = nextItems;
      setResumesState((prev) => ({
        loadedOnce: true,
        key: prev.key ?? fetchKey,
        items: nextItems,
        error: "",
      }));
      onResumesLoaded?.(nextItems);
      setResumeNotice(`Resume "${target.filename}" has been permanently deleted.`);
      toast.success(`Resume "${target.filename}" deleted.`);
      onResumeMutated?.();
      triggerRefresh();
      triggerBatchesRefresh();
    } catch (error) {
      const parsed = extractApiError(
        error,
        "Unable to delete this resume right now.",
      );
      setDeleteResumeError(parsed.message);
    } finally {
      deletingRef.current = false;
      setDeletingResume(false);
    }
  }

  return (
    <>
      <section
        id="job-workspace-panel-resumes"
        role="tabpanel"
        aria-labelledby="job-workspace-tab-resumes"
        hidden={hidden}
        className={hidden ? "hidden" : "space-y-5"}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <h2 id="job-resumes-section-heading" className="text-base font-bold text-ink">
              Resumes
            </h2>
            {resumesState.loadedOnce && !loadError && (
              <span className="text-xs font-medium text-ink-muted tabular-nums">
                · {resumes.length}
              </span>
            )}
          </div>
          {batches.length > 0 && (
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => {
                setActiveBatchId((prev) =>
                  prev && batches.some((b) => b.batch_id === prev)
                    ? prev
                    : (batches[0]?.batch_id || null),
                );
                setBatchDrawerOpen(true);
              }}
            >
              Upload batches ({batches.length})
            </Button>
          )}
        </div>

        {resumeNotice && (
          <GlobalNoticeBanner
            variant="success"
            message={resumeNotice}
            onDismiss={() => setResumeNotice("")}
          />
        )}

        {writable && (
          <ResumeUploadDropzone
            jobId={jobId}
            existingResumes={resumes}
            batches={batches}
            deletedResumeIds={deletedResumeIds}
            deletedBatchIds={deletedBatchIds}
            clearUploadToken={clearUploadToken}
            liveSyncActive={isLiveSyncing}
            onUploaded={handleUploaded}
            onInspectBatch={(batchId) => {
              setActiveBatchId(batchId);
              setBatchDrawerOpen(true);
            }}
            onInspectResume={(resumeId) => {
              setSelectedResumeId(resumeId);
            }}
          />
        )}

        <JobResumesTable
          resumes={resumes}
          loading={isFirstLoad}
          refreshing={isRefreshing}
          deletingResumeId={deletingResume ? (resumeToDelete?.id ?? null) : null}
          deletingAll={deletingAllResumes}
          liveSyncActive={isLiveSyncing}
          liveSyncError={syncError}
          liveSyncPaused={pausedOnError}
          error={loadError}
          statusAnnouncement={refreshAnnouncement}
          orgContext={orgContext}
          onRefresh={handleManualRefresh}
          onInspect={(resume) => {
            setSelectedResumeId(resume.id);
          }}
          onRequestDelete={handleRequestDelete}
          onRequestDeleteAll={handleRequestDeleteAll}
        />
      </section>

      <ResumeDetailDrawer
        open={!suppressOverlayDrawer && Boolean(selectedResume)}
        jobId={jobId}
        resume={selectedResume}
        decision={selectedResume ? (decisionsByResumeId?.get(selectedResume.id) ?? null) : null}
        screeningResult={selectedScreeningResult}
        activeWeights={selectedScreeningWeights}
        initialTab={selectedInitialTab}
        orgContext={orgContext}
        onDecisionUpdated={onDecisionUpdated}
        onClose={() => setSelectedResumeId(null)}
        onResumeUpdated={handleResumeUpdated}
        onRequestDelete={handleRequestDelete}
      />

      <BatchMonitorDrawer
        open={batchDrawerOpen}
        jobId={jobId}
        batchId={activeBatchId}
        batches={batches}
        orgContext={orgContext}
        onSelectBatchId={setActiveBatchId}
        onBatchUpdated={handleBatchUpdated}
        onRetrySuccess={() => {
          onResumeMutated?.();
          triggerRefresh();
          triggerBatchesRefresh();
        }}
        onRefreshBatches={triggerBatchesRefresh}
        onClose={() => setBatchDrawerOpen(false)}
      />

      <ConfirmDialog
        open={Boolean(resumeToDelete)}
        title={
          resumeToDelete
            ? `Delete "${resumeToDelete.filename}" permanently?`
            : "Delete resume permanently?"
        }
        description="This permanently removes the resume record, extracted text, and parsed skills from this job posting. This action cannot be undone."
        confirmLabel="Delete permanently"
        confirmLoadingLabel="Deleting..."
        cancelLabel="Cancel"
        variant="danger"
        loading={deletingResume}
        error={deleteResumeError}
        onConfirm={handleConfirmDeleteResume}
        onCancel={() => {
          if (!deletingResume) {
            setResumeToDelete(null);
            setDeleteResumeError("");
          }
        }}
      />

      <ConfirmDialog
        open={deleteAllDialogOpen}
        title={`Delete all ${resumes.length} ${resumes.length === 1 ? "resume" : "resumes"} permanently?`}
        description="This permanently removes every resume record, extracted text, parsed skills, and upload batch history for this job posting. This action cannot be undone."
        confirmLabel="Delete all permanently"
        confirmLoadingLabel="Deleting all..."
        cancelLabel="Cancel"
        variant="danger"
        loading={deletingAllResumes}
        error={deleteAllError}
        onConfirm={handleConfirmDeleteAllResumes}
        onCancel={() => {
          if (!deletingAllResumes) {
            setDeleteAllDialogOpen(false);
            setDeleteAllError("");
          }
        }}
      />
    </>
  );
}
