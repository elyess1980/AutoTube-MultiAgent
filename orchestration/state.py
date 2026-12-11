"""Video lifecycle and the shared state passed between pipeline steps."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class VideoStatus(StrEnum):
    IDEA = "idea"
    RESEARCHED = "researched"
    SCRIPTED = "scripted"
    REVIEWED = "reviewed"
    RENDERED = "rendered"
    APPROVED = "approved"
    REJECTED = "rejected"
    UPLOADED = "uploaded"
    FAILED = "failed"


S = VideoStatus

# The only legal moves. UPLOADED is reachable from APPROVED alone.
ALLOWED_TRANSITIONS: dict[VideoStatus, set[VideoStatus]] = {
    S.IDEA: {S.RESEARCHED, S.FAILED},
    S.RESEARCHED: {S.SCRIPTED, S.FAILED},
    S.SCRIPTED: {S.REVIEWED, S.FAILED},
    S.REVIEWED: {S.RENDERED, S.SCRIPTED, S.FAILED},
    S.RENDERED: {S.APPROVED, S.REJECTED, S.FAILED},
    S.APPROVED: {S.UPLOADED, S.RENDERED, S.FAILED},
    S.REJECTED: {S.SCRIPTED},
    S.UPLOADED: set(),
    S.FAILED: {S.IDEA},  # retry: the files on the disk are used again
}


class PipelineState(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    video_id: int
    topic: str = Field(min_length=5, max_length=200)
    status: VideoStatus = VideoStatus.IDEA
    error: str | None = None
