"""Generate missing historical embeddings, committing each successful batch."""

import argparse

from sqlalchemy import bindparam, func, select, update

from app.database.session import SessionLocal
from app.models import Message, SupportExample
from app.services.jina import JinaEmbeddings, estimated_tokens, format_customer_context

BATCH_SIZE = 32
MAX_BATCH_BYTES = 24_000


def pending_examples():
    with SessionLocal() as session:
        return session.execute(
            select(SupportExample.customer_message_id, Message.text, SupportExample.prior_context)
            .join(Message, Message.id == SupportExample.customer_message_id)
            .where(SupportExample.embedding.is_(None))
            .order_by(SupportExample.customer_message_id)
        ).all()


def batches(examples, batch_size):
    batch = []
    token_estimate = 0
    for row in examples:
        text = format_customer_context(row.text, row.prior_context)
        estimate = estimated_tokens([text])
        if estimate > MAX_BATCH_BYTES:
            raise ValueError(f"Example {row.customer_message_id} exceeds the local batch size cap")
        if batch and (len(batch) >= batch_size or token_estimate + estimate > MAX_BATCH_BYTES):
            yield batch
            batch, token_estimate = [], 0
        batch.append((row.customer_message_id, text))
        token_estimate += estimate
    if batch:
        yield batch


def store(batch, vectors):
    table = SupportExample.__table__
    statement = (
        update(table)
        .where(table.c.customer_message_id == bindparam("example_id"), table.c.embedding.is_(None))
        .values(embedding=bindparam("vector", type_=table.c.embedding.type))
    )
    with SessionLocal.begin() as session:
        session.execute(statement, [
            {"example_id": example_id, "vector": vector}
            for (example_id, _), vector in zip(batch, vectors, strict=True)
        ])


def counts():
    with SessionLocal() as session:
        total = session.scalar(select(func.count()).select_from(SupportExample))
        done = session.scalar(select(func.count()).select_from(SupportExample).where(SupportExample.embedding.is_not(None)))
        return done, total


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch-size", type=int, default=BATCH_SIZE, choices=range(1, 65), metavar="1-64")
    parser.add_argument("--delay", type=float, default=2.0, help="Minimum seconds between requests (at least 2)")
    parser.add_argument("--limit", type=int, help="Optional cap on missing examples in this run")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")

    examples = pending_examples()
    if args.limit:
        examples = examples[:args.limit]
    done, total = counts()
    print(f"Existing embeddings: {done}/{total}; generating {len(examples)} missing vectors.", flush=True)
    if not examples:
        return
    with JinaEmbeddings(delay=args.delay) as jina:
        for number, batch in enumerate(batches(examples, args.batch_size), start=1):
            vectors = jina.embed_documents([text for _, text in batch])
            store(batch, vectors)
            done, total = counts()
            print(
                f"Batch {number}: stored {len(batch)} vectors; {done}/{total} complete; "
                f"tokens this run: {jina.total_tokens}; 429 retries: {jina.rate_limit_retries}",
                flush=True,
            )
        print(f"Complete: {done}/{total}; tokens: {jina.total_tokens}; rate-limit retries: {jina.rate_limit_retries}", flush=True)


if __name__ == "__main__":
    main()
