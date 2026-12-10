"""Pydantic request bodies (and the action response model) for the API. Shapes: poc/api_shapes.md."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class CycleRequest(BaseModel):
    dataset_dir: str | None = None
    trigger: str = "button"


class ActorRequest(BaseModel):
    actor: str = "user"


class RejectRequest(BaseModel):
    actor: str = "user"
    reason: str | None = None


class ActionEdit(BaseModel):
    reason: str | None = None
    key: str | None = None
    payload: dict[str, Any] | None = None
    subject: str | None = None
    body: str | None = None

    def patch(self) -> dict:
        return self.model_dump(exclude_unset=True)


class WorkflowRunRequest(BaseModel):
    dataset_dir: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)


class ChatRequest(BaseModel):
    session_id: int | None = None
    text: str = Field(min_length=1)


class ReviewSettings(BaseModel):
    tier2_review: bool


class AttemptRequest(BaseModel):
    email: str = Field(min_length=3)
    type: str = "enrol"  # enrol | send
    sender_key: str = "alexa"
    channel: str = "apollo"
    domain: str | None = None


class SuppressionRequest(BaseModel):
    email: str = Field(min_length=3)
    reason: str = "manual"
    actor: str = "user"


class ContactLabel(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: int | None = None
    name: str | None = None
    email: str | None = None


class ActionOut(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: int
    type: str
    status: str
    workflow: str | None = None
    key: str | None = None
    tier: int | None = None
    reason: str | None = None
    evidence: list[Any] = Field(default_factory=list)
    contact: ContactLabel
    sender_key: str | None = None
    blocked_guard: str | None = None
    decided_by: str | None = None
    draft: dict[str, Any] | None = None
