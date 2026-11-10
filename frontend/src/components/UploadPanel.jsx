import { useRef, useState } from "react";
import client from "../api/client";
import { getErrorMessage } from "../api/errorMessage";
import ResumeBatchProgress from "./ResumeBatchProgress";
import {
  MAX_RESUME_BATCH_BYTES,
  MAX_RESUME_FILE_BYTES,
  MAX_RESUME_UPLOAD_FILES,
} from "../utils/uploadLimits";
import { markScoringStale } from "../utils/scoringState";

export default function UploadPanel({ jobId, onUploadSuccess, onProcessingComplete }) {
  const fileInput = useRef(null);
  const [selectedFiles, setSelectedFiles] = useState([]);
  const [batch, setBatch] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [uploaded, setUploaded] = useState(false);

  const selectFiles = (event) => {
    const files = Array.from(event.target.files || []);
    event.target.value = "";
    setError("");
    setUploaded(false);

    if (files.length > MAX_RESUME_UPLOAD_FILES) {
      setSelectedFiles([]);
      setError(`Choose no more than ${MAX_RESUME_UPLOAD_FILES} files per selection. No files were uploaded.`);
      return;
    }
    if (files.some((file) => file.size > MAX_RESUME_FILE_BYTES)) {
      setSelectedFiles([]);
      setError("Each resume must be no larger than 5 MiB. No files were uploaded.");
      return;
    }
    if (files.reduce((total, file) => total + file.size, 0) > MAX_RESUME_BATCH_BYTES) {
      setSelectedFiles([]);
      setError("The total batch size must not exceed 100 MiB. No files were uploaded.");
      return;
    }

    setSelectedFiles(files);
  };

  const uploadFiles = async () => {
    setBusy(true);
    setError("");
    setUploaded(false);
    const formData = new FormData();
    selectedFiles.forEach((file) => formData.append("files", file));

    try {
      const { data } = await client.post(`/jobs/${jobId}/resumes/batch`, formData);
      setBatch(data);
      setSelectedFiles([]);
      if (data.queued + data.processing + data.done > 0) {
        markScoringStale(jobId);
        onUploadSuccess();
      }
    } catch (requestError) {
      setError(getErrorMessage(requestError, "Upload failed."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="panel upload-panel">
      <p className="eyebrow">BUILD YOUR SHORTLIST</p><h2>Upload resumes</h2>
      <p className="panel-lede">
        Choose up to {MAX_RESUME_UPLOAD_FILES} PDF or DOCX files per batch, 5 MiB each (100 MiB total).
      </p>

      <label htmlFor="resume-files" className="field-label">Resume files</label>
      <input
        ref={fileInput}
        id="resume-files"
        type="file"
        multiple
        accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        onChange={selectFiles}
        disabled={busy}
        className="upload-input"
      />

      {selectedFiles.length > 0 && (
        <p className="selected-files" aria-live="polite">
          Selected: {selectedFiles.map((file) => file.name).join(", ")}
        </p>
      )}
      <button
        type="button"
        onClick={uploadFiles}
        disabled={busy || selectedFiles.length === 0}
        className="button button-primary"
      >
        {busy ? "Uploading..." : "Upload selected files"}
      </button>

      {error && <p className="alert alert-error" role="alert">{error}</p>}
      {busy && (
        <p className="scoring-message" role="status">
          Uploading {selectedFiles.length} file{selectedFiles.length === 1 ? "" : "s"}...
        </p>
      )}
      {uploaded && (
        <p className="alert alert-success" role="status">
          Resume processing finished. Run scoring again to include the new resumes.
        </p>
      )}
      {batch && <ResumeBatchProgress
        key={batch.batch_id}
        jobId={jobId}
        initialBatch={batch}
        onComplete={(completedBatch) => {
          setUploaded(completedBatch.done > 0);
          onProcessingComplete?.();
        }}
      />}
    </section>
  );
}
