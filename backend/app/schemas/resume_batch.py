from datetime import datetime
from typing import Literal

from pydantic import BaseModel


ResumeStatus = Literal["queued", "processing", "done", "failed"]


class ResumeBatchItemOut(BaseModel):
    item_id: int
    filename: str
    status: ResumeStatus
    resume_id: int | None = None
    failure_reason: str | None = None


class ResumeBatchOut(BaseModel):
    batch_id: str
    status: ResumeStatus
    total: int
    queued: int
    processing: int
    done: int
    failed: int
    created_at: datetime
    results: list[ResumeBatchItemOut]
