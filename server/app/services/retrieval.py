"""Exact cosine retrieval over the historical support examples."""

import math

from langchain_core.callbacks.manager import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from pydantic import ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import aliased

from app.database.session import SessionLocal
from app.models import Conversation, Message, SupportExample
from app.models.support_example import EMBEDDING_DIMENSION
from app.services.jina import JinaEmbeddings, format_customer_context


def similarity_search(query_vector: list[float], top_k: int = 5) -> list[Document]:
    """Search pgvector directly and hydrate the matching historical replies."""
    if not 1 <= top_k <= 50:
        raise ValueError("top_k must be between 1 and 50")
    if (
        len(query_vector) != EMBEDDING_DIMENSION
        or not all(math.isfinite(value) for value in query_vector)
        or not any(query_vector)
    ):
        raise ValueError(f"Expected a nonzero finite {EMBEDDING_DIMENSION}-dimensional query vector")

    customer = aliased(Message)
    support = aliased(Message)
    distance = SupportExample.embedding.cosine_distance(query_vector)
    statement = (
        select(
            SupportExample.customer_message_id,
            SupportExample.support_message_id,
            SupportExample.conversation_id,
            SupportExample.prior_context,
            SupportExample.context_truncated,
            SupportExample.attachment_or_link,
            Conversation.brand,
            customer.text.label("customer_text"),
            customer.language.label("customer_language"),
            customer.created_at.label("customer_created_at"),
            support.text.label("historical_reply"),
            support.language.label("reply_language"),
            support.created_at.label("reply_created_at"),
            distance.label("cosine_distance"),
        )
        .select_from(SupportExample)
        .join(Conversation, Conversation.id == SupportExample.conversation_id)
        .join(customer, customer.id == SupportExample.customer_message_id)
        .join(support, support.id == SupportExample.support_message_id)
        .where(SupportExample.embedding.is_not(None))
        .order_by(distance, SupportExample.customer_message_id)
        .limit(top_k)
    )

    with SessionLocal() as session:
        rows = session.execute(statement).all()

    documents = []
    for row in rows:
        context = format_customer_context(row.customer_text, row.prior_context)
        documents.append(Document(
            id=str(row.customer_message_id),
            page_content=f"Historical conversation:\n{context}\nHistorical support reply: {row.historical_reply}",
            metadata={
                "brand": row.brand,
                "conversation_id": row.conversation_id,
                "customer_message_id": row.customer_message_id,
                "support_message_id": row.support_message_id,
                "customer_language": row.customer_language,
                "reply_language": row.reply_language,
                "customer_created_at": row.customer_created_at.isoformat(),
                "reply_created_at": row.reply_created_at.isoformat(),
                "cosine_similarity": 1.0 - float(row.cosine_distance),
                "context_truncated": row.context_truncated,
                "attachment_or_link": row.attachment_or_link,
                "customer_text": row.customer_text,
                "historical_reply": row.historical_reply,
            },
        ))
    return documents


class SupportRetriever(BaseRetriever):
    """LangChain-compatible retriever; caller owns the reusable Jina client."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    embeddings: JinaEmbeddings = Field(exclude=True, repr=False)
    top_k: int = Field(default=5, ge=1, le=50)

    def retrieve(self, customer_text: str, prior_context: list[dict] | None = None) -> list[Document]:
        """Format a customer turn consistently with the stored passage embeddings."""
        if not customer_text.strip():
            raise ValueError("Customer message cannot be empty")
        if prior_context is not None and (
            not isinstance(prior_context, list)
            or any(
                not isinstance(turn, dict)
                or turn.get("role") not in ("customer", "support")
                or not isinstance(turn.get("text"), str)
                or not turn["text"].strip()
                for turn in prior_context
            )
        ):
            raise ValueError("Prior context must contain customer/support turns with nonempty text")
        return self.invoke(format_customer_context(customer_text, prior_context or []))

    def _get_relevant_documents(
        self, query: str, *, run_manager: CallbackManagerForRetrieverRun
    ) -> list[Document]:
        # invoke() accepts a formatted query; retrieve() is the customer-facing helper.
        if not query.strip():
            raise ValueError("Query cannot be empty")
        vector = self.embeddings.embed_query(query)
        return similarity_search(vector, top_k=self.top_k)
