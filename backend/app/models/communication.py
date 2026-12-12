from typing import List, Literal, Optional
from pydantic import BaseModel, Field, model_validator
from .project_request import AttachmentInput, AttachmentMeta

IdeaStatus = Literal["Pending", "Approved", "Rejected"]


class ProjectMessageCreate(BaseModel):
    content: str = Field(default="", max_length=4000)
    attachments: List[AttachmentInput] = Field(default_factory=list)

    @model_validator(mode="after")
    def require_content_or_attachment(self):
        if not self.content.strip() and not self.attachments:
            raise ValueError("Message must contain text content or at least one file attachment.")
        if len(self.attachments) > 3:
            raise ValueError("Maximum 3 attachments allowed per message.")
        return self


class ProjectMessageOut(BaseModel):
    id: str
    project_id: str
    project_name: str = ""
    sender_id: str
    sender_name: str
    sender_role: str
    recipient_id: Optional[str] = None
    content: str
    attachments: List[AttachmentMeta] = Field(default_factory=list)
    read_by: List[str] = Field(default_factory=list)
    is_read_by_me: bool = False
    created_at: str


class ConversationSummaryOut(BaseModel):
    project_id: str
    project_name: str
    project_status: str = ""
    counterpart_name: str
    counterpart_role: str
    last_message_preview: str = ""
    last_message_sender: str = ""
    last_message_at: Optional[str] = None
    unread_count: int = 0
    total_messages: int = 0


class ProjectMessagesThreadOut(BaseModel):
    project_id: str
    project_name: str
    counterpart_name: str
    counterpart_role: str
    unread_count: int = 0
    messages: List[ProjectMessageOut] = Field(default_factory=list)


class ProjectIdeaCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=180)
    description: str = Field(..., min_length=5, max_length=3000)


class ProjectIdeaDecisionRequest(BaseModel):
    decision: Literal["Approved", "Rejected"]
    decision_note: str = Field(default="", max_length=1000)


class ProjectIdeaOut(BaseModel):
    id: str
    project_id: str
    project_name: str = ""
    title: str
    description: str
    status: IdeaStatus = "Pending"
    submitted_by_id: str
    submitted_by_name: str
    submitted_by_role: str
    target_role: str
    decided_by_id: Optional[str] = None
    decided_by_name: Optional[str] = None
    decision_note: str = ""
    decided_at: Optional[str] = None
    created_at: str
    updated_at: str
