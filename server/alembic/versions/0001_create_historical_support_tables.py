""" create historical support tables

Revision ID: 0001
Revises: 
Create Date: 2026-12-17 22:30:14.653340
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from pgvector.sqlalchemy import Vector

revision: str = '0001'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table('conversations',
    sa.Column('id', sa.BigInteger(), autoincrement=False, nullable=False),
    sa.Column('brand', sa.String(length=100), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('ended_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('message_count', sa.Integer(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('messages',
    sa.Column('id', sa.BigInteger(), autoincrement=False, nullable=False),
    sa.Column('conversation_id', sa.BigInteger(), nullable=False),
    sa.Column('parent_id', sa.BigInteger(), nullable=True),
    sa.Column('role', sa.String(length=8), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('text', sa.Text(), nullable=False),
    sa.Column('language', sa.String(length=3), nullable=False),
    sa.Column('language_confidence', sa.Float(), nullable=True),
    sa.Column('unavailable_reply_ids', postgresql.ARRAY(sa.BigInteger()), nullable=False),
    sa.Column('out_of_scope_reply_ids', postgresql.ARRAY(sa.BigInteger()), nullable=False),
    sa.CheckConstraint("role IN ('customer', 'support')", name='ck_messages_role'),
    sa.CheckConstraint('language_confidence BETWEEN 0 AND 1', name='ck_messages_language_confidence'),
    sa.ForeignKeyConstraint(['conversation_id'], ['conversations.id'], ),
    sa.ForeignKeyConstraint(['parent_id'], ['messages.id'], initially='DEFERRED', deferrable=True),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_messages_conversation_created', 'messages', ['conversation_id', 'created_at'], unique=False)
    op.create_table('support_examples',
    sa.Column('customer_message_id', sa.BigInteger(), autoincrement=False, nullable=False),
    sa.Column('conversation_id', sa.BigInteger(), nullable=False),
    sa.Column('support_message_id', sa.BigInteger(), nullable=False),
    sa.Column('prior_context', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('context_truncated', sa.Boolean(), nullable=False),
    sa.Column('attachment_or_link', sa.Boolean(), nullable=False),
    sa.Column('embedding', Vector(1024), nullable=True),
    sa.ForeignKeyConstraint(['conversation_id'], ['conversations.id'], ),
    sa.ForeignKeyConstraint(['customer_message_id'], ['messages.id'], ),
    sa.ForeignKeyConstraint(['support_message_id'], ['messages.id'], ),
    sa.PrimaryKeyConstraint('customer_message_id'),
    sa.UniqueConstraint('support_message_id')
    )
    op.create_index('ix_support_examples_conversation', 'support_examples', ['conversation_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_support_examples_conversation', table_name='support_examples')
    op.drop_table('support_examples')
    op.drop_index('ix_messages_conversation_created', table_name='messages')
    op.drop_table('messages')
    op.drop_table('conversations')
