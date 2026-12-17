"""LangGraph orchestration: classify, retrieve, draft, then route."""
from typing import TypedDict

from langchain_core.documents import Document
from langgraph.graph import END, START, StateGraph
from sqlalchemy.exc import SQLAlchemyError

from app.services.gemini import GeminiAPIError, GeminiGenerator, SupportDraft
from app.services.jev import JevAPIError, JevClient, build_payload
from app.services.retrieval import SupportRetriever
from app.services.triage_policy import Action, TriageResult


class AgentInput(TypedDict, total=False):
    customer_text: str
    prior_context: list[dict]


class AgentState(AgentInput, total=False):
    triage: TriageResult
    documents: list[Document]
    draft: SupportDraft
    action: Action
    reasons: list[str]
    error_stage: str
    error: str


def build_support_graph(jev: JevClient, retriever: SupportRetriever, generator: GeminiGenerator):
    """Compile a reusable graph with caller-owned service clients."""

    def classify(state: AgentState) -> dict:
        # Validate before any external call and remove unrelated context fields.
        payload = build_payload(state.get("customer_text"), state.get("prior_context"))
        context = payload["state"]["prior_context"]
        try:
            return {"triage": jev.classify(state["customer_text"], context), "prior_context": context}
        except JevAPIError as exc:
            return {"error_stage": "classification", "error": str(exc)}

    def retrieve(state: AgentState) -> dict:
        try:
            documents = retriever.retrieve(state["customer_text"], state.get("prior_context", []))
            return {"documents": documents}
        except (RuntimeError, ValueError, SQLAlchemyError, KeyError, TypeError, AttributeError):
            return {"error_stage": "retrieval", "error": "Historical retrieval failed."}

    def generate(state: AgentState) -> dict:
        try:
            draft = generator.generate(state["customer_text"], state.get("prior_context", []),
                                       state["triage"], state["documents"])
            return {"draft": draft}
        except GeminiAPIError as exc:
            return {"error_stage": "generation", "error": str(exc)}

    def route_after_draft(state: AgentState) -> str:
        if state.get("error") or state["triage"].action == "escalate":
            return "human_review"
        if state["draft"].needs_human_review or not state["documents"]:
            return "human_review"
        return "ready"

    def human_review(state: AgentState) -> dict:
        reasons = []
        if "triage" in state and state["triage"].action == "escalate":
            reasons.extend(state["triage"].reasons)
        if state.get("error"):
            reasons.append(state["error"])
        if "documents" in state and not state["documents"]:
            reasons.append("No historical evidence was retrieved")
        if "draft" in state and state["draft"].needs_human_review:
            reasons.append(state["draft"].review_reason)
        return {"action": "escalate", "reasons": reasons}

    def ready(state: AgentState) -> dict:
        return {"action": "auto_handle", "reasons": state["triage"].reasons}

    def next_after_classify(state: AgentState) -> str:
        return "human_review" if state.get("error") else "retrieve"

    def next_after_retrieve(state: AgentState) -> str:
        return "human_review" if state.get("error") else "generate"

    graph = StateGraph(AgentState, input_schema=AgentInput)
    for name, node in (
        ("classify", classify), ("retrieve", retrieve), ("generate", generate),
        ("human_review", human_review), ("ready", ready),
    ):
        graph.add_node(name, node)
    graph.add_edge(START, "classify")
    graph.add_conditional_edges("classify", next_after_classify, ["human_review", "retrieve"])
    graph.add_conditional_edges("retrieve", next_after_retrieve, ["human_review", "generate"])
    graph.add_conditional_edges("generate", route_after_draft, ["human_review", "ready"])
    graph.add_edge("human_review", END)
    graph.add_edge("ready", END)
    return graph.compile()


def summarize_result(state: AgentState) -> dict:
    """Expose the draft and its provenance without dumping historical messages."""
    triage = state.get("triage")
    draft = state.get("draft")
    return {
        "intent": triage.intent if triage else None,
        "urgency": triage.urgency if triage else None,
        "triage_action": triage.action if triage else None,
        "action": state["action"],
        "reasons": state["reasons"],
        "draft": draft.model_dump() if draft else None,
        "retrieved_sources": [
            {"id": doc.id, "similarity": doc.metadata.get("cosine_similarity")}
            for doc in state.get("documents", [])
        ],
        "error_stage": state.get("error_stage"),
    }
