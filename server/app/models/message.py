from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Float, ForeignKey, String, Text, Index
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("role IN ('customer', 'support')", name="ck_messages_role"),
        CheckConstraint("language_confidence BETWEEN 0 AND 1", name="ck_messages_language_confidence"),
        Index("ix_messages_conversation_created", "conversation_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id"))
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("messages.id", deferrable=True, initially="DEFERRED")
    )
    role: Mapped[str] = mapped_column(String(8))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    text: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(String(3))
    language_confidence: Mapped[float | None] = mapped_column(Float)
    unavailable_reply_ids: Mapped[list[int]] = mapped_column(ARRAY(BigInteger))
    out_of_scope_reply_ids: Mapped[list[int]] = mapped_column(ARRAY(BigInteger))
