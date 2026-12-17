"""Load the historical CSV files only; evaluation data stays outside PostgreSQL."""

import csv
import json
from collections import defaultdict
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.core.config import ROOT
from app.database.session import SessionLocal
from app.models import Conversation, Message, SupportExample

DATA_DIR = ROOT / "clean_data"
BRAND = "AmazonHelp"
BATCH_SIZE = 500


def read_csv(filename):
    with (DATA_DIR / filename).open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def parse_ids(value):
    return [int(item) for item in value.split(",") if item]


def parse_bool(value):
    if value not in ("true", "false"):
        raise ValueError(f"Invalid boolean: {value}")
    return value == "true"


def prepare_data():
    messages = []
    groups = defaultdict(list)
    for row in read_csv("historical_threads.csv"):
        message = {
            "id": int(row["tweet_id"]),
            "conversation_id": int(row["thread_id"]),
            "parent_id": int(row["parent_tweet_id"]) if row["parent_tweet_id"] else None,
            "role": row["role"],
            "created_at": datetime.fromisoformat(row["created_at"]),
            "text": row["text"],
            "language": row["language"],
            "language_confidence": float(row["language_confidence"]) if row["language_confidence"] else None,
            "unavailable_reply_ids": parse_ids(row["unavailable_reply_ids"]),
            "out_of_scope_reply_ids": parse_ids(row["out_of_scope_reply_ids"]),
        }
        messages.append(message)
        groups[message["conversation_id"]].append(message)

    by_id = {message["id"]: message for message in messages}
    if len(by_id) != len(messages):
        raise ValueError("Duplicate message IDs in historical CSV")

    conversations = [
        {
            "id": conversation_id,
            "brand": BRAND,
            "started_at": min(message["created_at"] for message in group),
            "ended_at": max(message["created_at"] for message in group),
            "message_count": len(group),
        }
        for conversation_id, group in groups.items()
    ]

    for message in messages:
        parent_id = message["parent_id"]
        if parent_id is None:
            if message["id"] != message["conversation_id"]:
                raise ValueError(f"Unexpected root message: {message['id']}")
        elif parent_id not in by_id or by_id[parent_id]["conversation_id"] != message["conversation_id"]:
            raise ValueError(f"Invalid parent for message {message['id']}")

    examples = []
    for row in read_csv("historical_conversations.csv"):
        conversation_id = int(row["thread_id"])
        customer_id = int(row["customer_tweet_id"])
        support_id = int(row["support_tweet_id"])
        customer, support = by_id[customer_id], by_id[support_id]
        if (
            customer["conversation_id"] != conversation_id
            or support["conversation_id"] != conversation_id
            or customer["role"] != "customer"
            or support["role"] != "support"
            or support["parent_id"] != customer_id
            or support["created_at"] < customer["created_at"]
            or customer["text"] != row["customer_text"]
            or support["text"] != row["historical_reply"]
        ):
            raise ValueError(f"Invalid customer/support example: {customer_id}")

        context = json.loads(row["prior_context"])
        ancestor_ids = set()
        ancestor_id = customer["parent_id"]
        while ancestor_id is not None and ancestor_id not in ancestor_ids:
            ancestor_ids.add(ancestor_id)
            ancestor_id = by_id[ancestor_id]["parent_id"]
        for turn in context:
            turn_id = int(turn["tweet_id"])
            if turn_id not in ancestor_ids or by_id[turn_id]["created_at"] > customer["created_at"]:
                raise ValueError(f"Invalid prior context for message {customer_id}")

        examples.append({
            "customer_message_id": customer_id,
            "conversation_id": conversation_id,
            "support_message_id": support_id,
            "prior_context": context,
            "context_truncated": parse_bool(row["context_truncated"]),
            "attachment_or_link": parse_bool(row["attachment_or_link"]),
        })

    if len({row["customer_message_id"] for row in examples}) != len(examples):
        raise ValueError("Duplicate retrieval examples")
    return conversations, messages, examples


def insert_rows(session, model, rows):
    table = model.__table__
    primary_key = list(table.primary_key.columns)
    inserted = 0
    for offset in range(0, len(rows), BATCH_SIZE):
        statement = (
            insert(table).values(rows[offset:offset + BATCH_SIZE])
            .on_conflict_do_nothing(index_elements=primary_key)
            .returning(primary_key[0])
        )
        inserted += len(session.execute(statement).scalars().all())
    return inserted


def main():
    conversations, messages, examples = prepare_data()
    batches = ((Conversation, conversations), (Message, messages), (SupportExample, examples))

    # A failed validation or insert rolls back the entire import.
    with SessionLocal.begin() as session:
        for model, records in batches:
            inserted = insert_rows(session, model, records)
            count = session.scalar(select(func.count()).select_from(model))
            if count != len(records):
                raise RuntimeError(f"Unexpected count in {model.__tablename__}: {count}; expected {len(records)}")
            print(f"{model.__tablename__}: {inserted} inserted, {count} total")

    print("Historical import committed. Evaluation CSVs and embeddings were not imported.")


if __name__ == "__main__":
    main()
