# Resume data privacy policy

Resumes and extracted candidate details are personal data. Use only material
provided with permission and anonymize it before using it as demo or evaluation
data.

## Access and upload controls

- Resume endpoints require authentication and verify that the recruiter owns
  the parent job.
- Resume extraction supports English-language PDF and DOCX. Scanned PDFs are
  OCR-processed locally on the worker; other languages are not supported.
- OCR is limited to five pages per PDF and 15 seconds per page. PDF pages are
  rendered at a bounded resolution before Tesseract processing. The overall
  worker timeout remains 120 seconds. Unreadable scans, missing Tesseract, and
  pages over the OCR limit receive a per-file failure reason.
- Each file is limited to 5 MiB; a batch contains at most 100 files and
  100 MiB of file payload. A recruiter may have at most 500 queued or
  processing resumes at once. The application checks aggregate file bytes
  after multipart parsing; the deployment server/proxy must also enforce a
  request-body limit that includes multipart overhead.
- Files are accepted only when the filename extension, declared MIME type,
  and PDF or DOCX structure agree. DOCX archives are limited to 1,000 entries
  and 25 MiB of uncompressed entry size.
- The original filename is kept only as a display value; it is never used as a
  storage path. Queued originals use random names in a private local directory
  shared by the API and worker, and are not executed.
- The queued original is deleted after processing succeeds or fails. Only
  extracted text, parsed details, and scores remain in the database.
- Redis stores the task queue with append-only persistence enabled by the
  development Compose service. Production Redis must have durable storage and
  appropriate authentication/TLS. Queue data contains task references, not
  resume text or file bytes.
- A resume processing task has a hard 120-second RQ timeout. The default local
  setup runs one worker process, so only one resume is parsed at a time.
  At most 500 resumes per recruiter can be queued or processing. Text-based
  PDFs do not have a general page-count limit, and there is no per-worker
  CPU/memory quota; deployment request limits and worker resource limits remain
  necessary.
- Resume parsing and OCR run in the worker process. OCR uses the local
  Tesseract executable with English language data; resume text and page images
  are not sent to a hosted OCR service. Install Tesseract on every worker host.
  Sentence-transformer inference
  still runs locally in the API process; its model artifact can be downloaded
  on first use. Resume text is not intentionally sent to hosted inference.
- The API and worker must share the same private upload directory. If running
  on separate hosts, mount encrypted persistent shared storage at the same
  path; local disk on one host is not shared across machines.

Only process resumes the recruiter is authorized to use. Demo and evaluation
resumes must be permissioned and anonymized or synthetic. Do not commit resume
content or log extracted resume text.

## Retention and deletion

Resume records, extracted text, parsed details, and associated scores are kept
for at most `RESUME_RETENTION_DAYS` days (default: 180), unless the recruiter
deletes the resume earlier. Configure a daily scheduled task to run this command
from `backend/`:

```sh
.venv/bin/python -m app.cleanup_expired_resumes
```

Example daily cron entry (replace the path with the absolute backend directory):

```cron
0 3 * * * cd /path/to/smart-resume-screener/backend && .venv/bin/python -m app.cleanup_expired_resumes
```

The authenticated owner can also delete a resume immediately using
`DELETE /jobs/{job_id}/resumes/{resume_id}`. This removes its extracted text,
parsed data, legacy score, and per-run score rows. The cleanup command also removes expired batch records and stale files left
behind by interrupted processing.

## Operational requirements

- Keep application and database secrets in ignored local environment files or
  a deployment secret manager; never use the seed script's demo account with a
  shared or production database.
- Schedule the cleanup task and verify its logs as part of deployment. The
  application does not create an operating-system scheduler automatically.
- Backups may retain deleted data according to the backup system's separate
  expiry policy; production deployments must define that policy too.
