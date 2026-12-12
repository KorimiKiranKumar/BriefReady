from typing import Any, Dict, Literal
from pydantic import BaseModel, Field

AuditAction = Literal[
    "request_submitted",
    "request_accepted",
    "request_rejected",
    "project_created",
    "brief_generated",
    "brief_edited",
    "clarification_asked",
    "clarification_answered",
    "clarification_applied",
    "initial_scope_shared",
    "initial_scope_approved",
    "initial_scope_revision_requested",
    "proposal_created",
    "proposal_submitted",
    "client_approved",
    "client_rejected",
    "modification_requested",
    "scope_updated",
    "budget_changed",
    "deadline_changed",
    "deliverable_updated",
    "project_archived",
    "estimate_generated",
    "estimation_config_updated",
    "risk_assessed",
    "risk_action_updated",
    "message_sent",
    "idea_suggested",
    "idea_decided",
]


class ActivityLogOut(BaseModel):
    id: str
    project_id: str
    project_name: str = ""
    actor_id: str
    actor_name: str
    actor_role: str
    action: AuditAction
    summary: str
    metadata: Dict[str, Any] = Field(default_factory=dict)
    created_at: str
