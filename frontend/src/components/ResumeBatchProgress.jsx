import { useEffect, useRef, useState } from "react";
import client from "../api/client";
import { getErrorMessage } from "../api/errorMessage";

const isActive = (status) => status === "queued" || status === "processing";

export default function ResumeBatchProgress({ jobId, initialBatch, onUpdate, onComplete }) {
  const [batch, setBatch] = useState(initialBatch);
  const [error, setError] = useState("");
  const completedBatchIds = useRef(new Set());
  const callbacks = useRef({ onUpdate, onComplete });

  useEffect(() => {
    callbacks.current = { onUpdate, onComplete };
  }, [onUpdate, onComplete]);

  useEffect(() => {
    if (!isActive(batch.status)) return undefined;
    let active = true;

    const refresh = async () => {
      try {
        const { data } = await client.get(`/jobs/${jobId}/resumes/batches/${batch.batch_id}`);
        if (!active) return;
        setBatch(data);
        setError("");
        callbacks.current.onUpdate?.(data);
        if (!isActive(data.status) && !completedBatchIds.current.has(data.batch_id)) {
          completedBatchIds.current.add(data.batch_id);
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

  const finished = batch.done + batch.failed;
  const percent = batch.total ? Math.round((finished / batch.total) * 100) : 0;

  return (
    <section className="resume-batch-progress" aria-label="Resume batch progress">
      <div className="resume-batch-heading">
        <strong>{isActive(batch.status) ? "Processing resumes" : "Resume processing complete"}</strong>
        <span>{finished} of {batch.total} finished</span>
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
          </li>
        ))}
      </ul>
    </section>
  );
}
