"""Stable, typed request and response contracts for the support UI."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.services.agent import AgentState
from app.services.gemini import SupportDraft
from app.services.triage_policy import Action, TriageResult

MessageText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)]


class ConversationTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["customer", "support"]
    text: MessageText


class AgentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    customer_text: MessageText
    prior_context: list[ConversationTurn] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def check_context_size(self):
        size = len(self.customer_text.encode("utf-8")) + sum(
            len(turn.text.encode("utf-8")) for turn in self.prior_context
        )
        if size > 24_000:
            raise ValueError("Combined conversation text must not exceed 24,000 UTF-8 bytes")
        return self


class RetrievalHit(BaseModel):
    rank: int
    source_id: str
    conversation_id: str
    support_message_id: str
    brand: str
    cosine_similarity: float
    customer_text: str
    historical_reply: str
    customer_language: str
    reply_language: str
    customer_created_at: str
    reply_created_at: str
    excerpt: str
    context_truncated: bool
    attachment_or_link: bool
    used_in_draft: bool


class RoutingDecision(BaseModel):
    action: Action
    requires_human_review: bool
    reasons: list[str]


class WorkflowError(BaseModel):
    stage: Literal["classification", "retrieval", "generation"]
    message: str


class AgentResponse(BaseModel):
    jev: TriageResult | None
    rag_results: list[RetrievalHit]
    decision: RoutingDecision
    draft: SupportDraft | None
    error: WorkflowError | None

    @classmethod
    def from_state(cls, state: AgentState):
        draft = state.get("draft")
        cited_ids = set(draft.source_ids) if draft else set()
        hits = []
        for rank, doc in enumerate(state.get("documents", []), start=1):
            meta = doc.metadata
            hits.append(RetrievalHit(
                rank=rank,
                source_id=str(doc.id),
                conversation_id=str(meta["conversation_id"]),
                support_message_id=str(meta["support_message_id"]),
                brand=meta["brand"],
                cosine_similarity=meta["cosine_similarity"],
                customer_text=meta["customer_text"],
                historical_reply=meta["historical_reply"],
                customer_language=meta["customer_language"],
                reply_language=meta["reply_language"],
                customer_created_at=meta["customer_created_at"],
                reply_created_at=meta["reply_created_at"],
                excerpt=doc.page_content,
                context_truncated=meta["context_truncated"],
                attachment_or_link=meta["attachment_or_link"],
                used_in_draft=doc.id in cited_ids,
            ))
        return cls(
            jev=state.get("triage"),
            rag_results=hits,
            decision=RoutingDecision(
                action=state["action"],
                requires_human_review=state["action"] == "escalate",
                reasons=state["reasons"],
            ),
            draft=draft,
            error=WorkflowError(stage=state["error_stage"], message=state["error"])
            if state.get("error_stage") else None,
        )
