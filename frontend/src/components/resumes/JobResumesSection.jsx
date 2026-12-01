import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { listJobBatches } from "../../api/batchesApi.js";
import { extractApiError } from "../../api/errorMessage.js";
import { deleteResume, listResumes } from "../../api/resumesApi.js";
import { useJobResumesLiveSync } from "../../hooks/useJobResumesLiveSync.js";
import {
  detectResumeStatusTransitions,
  hasInFlightJobWork,
  upsertResumeItem,
} from "../../utils/resumeLiveSync.js";
import { sanitizeResumeFilename } from "../../utils/resumeUploadValidation.js";
import { canWriteJobs } from "../../utils/rolePermissions.js";
import { markScoringStale } from "../../utils/scoringState.js";
import BatchDetailPanel from "../batches/BatchDetailPanel.jsx";
import BatchHistoryPanel from "../batches/BatchHistoryPanel.jsx";
import GlobalNoticeBanner from "../feedback/GlobalNoticeBanner.jsx";
import ConfirmDialog from "../ui/ConfirmDialog.jsx";
import JobResumesTable from "./JobResumesTable.jsx";
import ResumeDetailDrawer from "./ResumeDetailDrawer.jsx";
import ResumeUploadDropzone from "./ResumeUploadDropzone.jsx";

const EMPTY_RESUMES = [];
const EMPTY_BATCHES = [];

export default function JobResumesSection({
  jobId,
  orgContext,
  hidden = false,
  selectedResumeId: controlledSelectedResumeId,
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

  // Batch monitoring state (job-scoped GET /jobs/{jobId}/resumes/batches)
  const [batchesRefreshToken, setBatchesRefreshToken] = useState(0);
  const batchesFetchKey = `${activeOrganizationId ?? "none"}:${jobId}:${batchesRefreshToken}`;
  const [batchesState, setBatchesState] = useState({
    loadedOnce: false,
    key: null,
    items: EMPTY_BATCHES,
    error: "",
  });
  const [selectedBatchId, setSelectedBatchId] = useState(null);
  const [sessionFileCache, setSessionFileCache] = useState(() => new Map());
  const [deletedResumeIds, setDeletedResumeIds] = useState(() => new Set());

  const isFirstLoad = !resumesState.loadedOnce;
  const isRefreshing = resumesState.loadedOnce && resumesState.key !== fetchKey;
  const resumes = resumesState.items;
  const loadError = resumesState.error;

  const isBatchesFirstLoad = !batchesState.loadedOnce;
  const isBatchesRefreshing = batchesState.loadedOnce && batchesState.key !== batchesFetchKey;
  const batches = batchesState.items;
  const batchesError = batchesState.error;

  const resumesRef = useRef(resumes);
  useEffect(() => {
    resumesRef.current = resumes;
  }, [resumes]);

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

      if (transitions.newlyDone > 0) {
        markScoringStale(jobId);
        onResumeMutated?.();
        const doneMsg =
          transitions.newlyDone === 1
            ? "1 resume finished processing."
            : `${transitions.newlyDone} resumes finished processing.`;
        setRefreshAnnouncement(doneMsg);
        toast.success(doneMsg);
      } else if (transitions.newlyFailed > 0) {
        const failMsg =
          transitions.newlyFailed === 1
            ? "1 resume failed during processing."
            : `${transitions.newlyFailed} resumes failed during processing.`;
        setRefreshAnnouncement(failMsg);
        toast.error(failMsg);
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

  const handleManualBatchesRefresh = useCallback(() => {
    triggerBatchesRefresh();
    if (pausedOnError) {
      void syncNow();
    }
  }, [pausedOnError, syncNow, triggerBatchesRefresh]);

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
      const files = Array.isArray(payload?.files) ? payload.files : [];
      if (files.length > 0) {
        setSessionFileCache((prev) => {
          const next = new Map(prev);
          for (const file of files) {
            const name = sanitizeResumeFilename(file?.name);
            if (name) next.set(name, file);
          }
          return next;
        });
      }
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

  const handleOpenBatch = useCallback(
    (batchId) => {
      setSelectedResumeId(null);
      setSelectedBatchId(batchId);
    },
    [setSelectedResumeId],
  );

  const handleCompletedWorkChanged = useCallback(() => {
    invalidateInFlight();
    onResumeMutated?.();
    triggerRefresh();
  }, [invalidateInFlight, onResumeMutated, triggerRefresh]);

  const selectedBatch = useMemo(
    () => batches.find((item) => item.batch_id === selectedBatchId) ?? null,
    [batches, selectedBatchId],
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
            liveSyncActive={isLiveSyncing}
            onUploaded={handleUploaded}
            onInspectBatch={handleOpenBatch}
            onInspectResume={(resumeId) => {
              setSelectedBatchId(null);
              setSelectedResumeId(resumeId);
            }}
          />
        )}

        <JobResumesTable
          resumes={resumes}
          loading={isFirstLoad}
          refreshing={isRefreshing}
          deletingResumeId={deletingResume ? (resumeToDelete?.id ?? null) : null}
          liveSyncActive={isLiveSyncing}
          liveSyncError={syncError}
          liveSyncPaused={pausedOnError}
          error={loadError}
          statusAnnouncement={refreshAnnouncement}
          orgContext={orgContext}
          onRefresh={handleManualRefresh}
          onInspect={(resume) => {
            setSelectedBatchId(null);
            setSelectedResumeId(resume.id);
          }}
          onRequestDelete={handleRequestDelete}
        />

        <BatchHistoryPanel
          batches={batches}
          loading={isBatchesFirstLoad}
          refreshing={isBatchesRefreshing}
          liveSyncActive={isLiveSyncing}
          error={batchesError}
          onRefresh={handleManualBatchesRefresh}
          onSelectBatch={handleOpenBatch}
        />
      </section>

      <BatchDetailPanel
        open={Boolean(selectedBatch)}
        jobId={jobId}
        batch={selectedBatch}
        orgContext={orgContext}
        sessionFileCache={sessionFileCache}
        onClose={() => setSelectedBatchId(null)}
        onBatchUpdated={handleBatchUpdated}
        onCompletedWorkChanged={handleCompletedWorkChanged}
        onInspectResume={(resumeId) => {
          setSelectedBatchId(null);
          setSelectedResumeId(resumeId);
        }}
      />

      <ResumeDetailDrawer
        open={Boolean(selectedResume)}
        jobId={jobId}
        resume={selectedResume}
        orgContext={orgContext}
        onClose={() => setSelectedResumeId(null)}
        onResumeUpdated={handleResumeUpdated}
        onRequestDelete={handleRequestDelete}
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
    </>
  );
}
