"""Approval queue, workflows and suppressions."""

from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy.orm import Session

from app import services
from app.api.deps import DB, handle
from app.schemas import (
    ActionEdit,
    ActionOut,
    ActorRequest,
    AttemptRequest,
    RejectRequest,
    ReviewSettings,
    SuppressionRequest,
    WorkflowRunRequest,
)

router = APIRouter()


@router.get("/actions", response_model=list[ActionOut])
@handle
def list_actions(
    status: str | None = None,
    workflow: str | None = None,
    sender: str | None = None,
    tier: int | None = None,
    type: str | None = None,
    db: Session = DB,
):
    return services.list_actions(db, status, workflow, sender, tier, type)


@router.post("/actions/{action_id}/approve", response_model=ActionOut)
@handle
def approve(action_id: int, body: ActorRequest | None = None, db: Session = DB):
    return services.approve_action(db, action_id, (body or ActorRequest()).actor)


@router.post("/actions/{action_id}/reject", response_model=ActionOut)
@handle
def reject(action_id: int, body: RejectRequest | None = None, db: Session = DB):
    b = body or RejectRequest()
    return services.reject_action(db, action_id, b.actor, b.reason)


@router.put("/actions/{action_id}", response_model=ActionOut)
@handle
def edit(action_id: int, body: ActionEdit, db: Session = DB):
    return services.edit_action(db, action_id, body.patch())


@router.get("/workflows/status")
@handle
def workflows_status(db: Session = DB):
    return services.workflow_status(db)


@router.post("/workflows/{name}/run")
@handle
def run_workflow(name: str, body: WorkflowRunRequest | None = None, db: Session = DB):
    b = body or WorkflowRunRequest()
    return services.run_workflow(db, name, b.dataset_dir, dict(b.params))


@router.post("/suppressions")
@handle
def suppress(body: SuppressionRequest, db: Session = DB):
    return services.suppress_contact(db, body.email, body.reason, body.actor)


@router.post("/attempts")
@handle
def attempt(body: AttemptRequest, db: Session = DB):
    """Try an automated send or enrolment: the guards decide (demo of G1-G5). Blocked tries are audited."""
    return services.attempt_action(
        db, body.email, body.type, body.sender_key, body.channel, actor="user", domain=body.domain
    )


@router.get("/settings/review")
@handle
def get_review(db: Session = DB):
    return services.review_settings(db)


@router.put("/settings/review")
@handle
def put_review(body: ReviewSettings, db: Session = DB):
    return services.set_review_settings(db, body.tier2_review)
