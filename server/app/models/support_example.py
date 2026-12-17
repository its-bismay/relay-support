from pgvector.sqlalchemy import Vector
from sqlalchemy import Boolean, ForeignKey, Index
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base

EMBEDDING_DIMENSION = 1024


class SupportExample(Base):
    __tablename__ = "support_examples"
    __table_args__ = (Index("ix_support_examples_conversation", "conversation_id"),)

    customer_message_id: Mapped[int] = mapped_column(
        ForeignKey("messages.id"), primary_key=True, autoincrement=False
    )
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id"))
    support_message_id: Mapped[int] = mapped_column(ForeignKey("messages.id"), unique=True)
    prior_context: Mapped[list[dict]] = mapped_column(JSONB)
    context_truncated: Mapped[bool] = mapped_column(Boolean)
    attachment_or_link: Mapped[bool] = mapped_column(Boolean)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIMENSION), nullable=True)
