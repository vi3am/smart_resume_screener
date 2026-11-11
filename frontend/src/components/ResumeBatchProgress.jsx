import { useEffect, useRef, useState } from "react";
import client from "../api/client";
import { getErrorMessage } from "../api/errorMessage";

const isActive = (status) => status === "queued" || status === "processing";

export default function ResumeBatchProgress({
  jobId,
  initialBatch,
  canRetry = false,
  onUpdate,
  onComplete,
}) {
  const [batch, setBatch] = useState(initialBatch);
  const [error, setError] = useState("");
  const [retryFiles, setRetryFiles] = useState({});
  const [retryingItemId, setRetryingItemId] = useState(null);
  const callbacks = useRef({ onUpdate, onComplete });

  useEffect(() => {
    callbacks.current = { onUpdate, onComplete };
  }, [onUpdate, onComplete]);

  useEffect(() => {
    if (!isActive(batch.status)) return undefined;
    let active = true;
    let completionNotified = false;

    const refresh = async () => {
      try {
        const { data } = await client.get(`/jobs/${jobId}/resumes/batches/${batch.batch_id}`);
        if (!active) return;
        setBatch(data);
        setError("");
        callbacks.current.onUpdate?.(data);
        if (!isActive(data.status) && !completionNotified) {
          completionNotified = true;
          callbacks.current.onComplete?.(data);
        }
      } catch (requestError) {
        if (active) setError(getErrorMessage(requestError, "Could not refresh resume processing status."));
      }
    };

    const intervalId = window.setInterval(refresh, 1500);
    refresh();
    return () => {
      active = false;
      window.clearInterval(intervalId);
    };
  }, [jobId, batch.batch_id, batch.status]);

  const retryItem = async (item) => {
    const file = retryFiles[item.item_id];
    if (!file) return;
    setRetryingItemId(item.item_id);
    setError("");
    const formData = new FormData();
    formData.append("file", file);
    try {
      const { data } = await client.post(
        `/jobs/${jobId}/resumes/batches/${batch.batch_id}/items/${item.item_id}/retry`,
        formData,
      );
      setBatch(data);
      setRetryFiles((current) => {
        const next = { ...current };
        delete next[item.item_id];
        return next;
      });
      callbacks.current.onUpdate?.(data);
    } catch (requestError) {
      setError(getErrorMessage(requestError, `Could not retry ${item.filename}.`));
    } finally {
      setRetryingItemId(null);
    }
  };

  const finished = batch.done + batch.failed;
  const percent = batch.total ? Math.round((finished / batch.total) * 100) : 0;

  return (
    <section className="resume-batch-progress" aria-label="Resume batch progress">
      <div className="resume-batch-heading">
        <strong>{isActive(batch.status) ? "Processing resumes" : "Resume processing complete"}</strong>
        <span>{new Date(batch.created_at).toLocaleString()} · {finished} of {batch.total} finished</span>
      </div>
      <progress value={finished} max={batch.total} aria-label={`${percent}% of resumes processed`} />
      <p className="resume-batch-counts">
        {batch.queued} queued · {batch.processing} processing · {batch.done} ready · {batch.failed} failed
      </p>
      {error && <p className="alert alert-error" role="alert">{error}</p>}
      <ul className="upload-results">
        {batch.results.map((item, index) => (
          <li
            key={`${batch.batch_id}:${index}`}
            className={item.status === "failed" ? "upload-result upload-result-failed" : "upload-result"}
          >
            <span className="upload-result-filename">{item.filename}</span>
            <strong>
              {item.status === "queued" ? "Queued"
                : item.status === "processing" ? "Processing"
                  : item.status === "done" ? "Processed successfully" : "Processing failed"}
            </strong>
            {item.failure_reason && <span>{item.failure_reason}</span>}
            {canRetry && item.status === "failed" && (
              <div className="upload-result-retry">
                <input
                  type="file"
                  accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                  aria-label={`Choose a replacement file for ${item.filename}`}
                  onChange={(event) => {
                    const file = event.target.files?.[0];
                    if (file) setRetryFiles((current) => ({ ...current, [item.item_id]: file }));
                    event.target.value = "";
                  }}
                  disabled={retryingItemId !== null}
                />
                <button
                  type="button"
                  onClick={() => retryItem(item)}
                  disabled={!retryFiles[item.item_id] || retryingItemId !== null}
                >
                  {retryingItemId === item.item_id ? "Retrying..." : "Retry file"}
                </button>
              </div>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
