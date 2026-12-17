# Database setup

The backend currently contains only SQLAlchemy models, an Alembic migration,
and historical CSV ingestion. It does not require FastAPI or AI credentials.

From the repository root:

```sh
docker compose up -d --wait
cd server
uv sync --locked
uv run alembic upgrade head
uv run python -m scripts.ingest_data
```

The local database defaults match `../.env.example`. Copy that file to
`../.env` before changing settings. PostgreSQL is available locally on port 5433.

| Table | Contents |
|---|---|
| conversations | 1,000 historical threads |
| messages | 4,281 tweets with parent links, roles and language metadata |
| support_examples | 1,753 historical customer/reply pairs referencing messages |

Each pair has its prior conversation context and a nullable `vector(1024)` column,
ready for the planned Jina embeddings v3. No embeddings are generated here.

The importer reads only `historical_threads.csv` and `historical_conversations.csv`.
Evaluation CSVs remain outside the database. Importing is transactional and
insert-only: rerunning the same dataset skips existing primary keys. It does
not update existing records if source data is changed.

To verify the database schema against the models:

```sh
uv run alembic check
```

## Generate historical embeddings

Add your Jina key to the ignored root `.env`:

```dotenv
JINA_API_KEY=
```

Then, from `server/`:

```sh
uv sync --locked
uv run python -m scripts.embed_data
```

The embedding client uses `jina-embeddings-v3` with 1,024 dimensions,
normalized float vectors and `retrieval.passage` for historical examples
(`retrieval.query` for incoming messages). Each passage combines the
customer message with its prior conversation context; the subsequent
historical support reply is not embedded.

The script processes only rows with NULL embeddings, in sequential batches
of up to 32. It enforces a minimum two-second interval between requests and
a rolling local budget of 30 requests and 60,000 tokens per minute, with
bounded retries for rate-limit and transient server errors. Each successful
batch is committed independently, so an interrupted run resumes safely.
The database and API key are not logged. Evaluation data is never embedded.

To test a small number of missing examples first:

```sh
uv run python -m scripts.embed_data --limit 5
```

## Similarity retrieval

The LangChain Core `SupportRetriever` uses Jina's `retrieval.query` mode for a
customer message and its optional earlier turns. PostgreSQL ranks the stored
historical vectors by exact cosine distance, then joins their customer and
support messages into LangChain documents. Each document includes the
historical context, actual support reply, source IDs, language codes,
timestamps and cosine similarity.

From `server/`:

```sh
uv sync --locked
uv run python -m scripts.retrieve "My package hasn't arrived" --top-k 5
uv run python -m unittest discover -s tests -v
uv run python -m scripts.check_retrieval
```

For follow-ups, pass a JSON file with an ordered list of
`{"role": "customer", "text": "..."}` / `{"role": "support", "text": "..."}`
turns via `--context path/to/context.json`.

Only the live searches call Jina. The database integration tests reuse a
stored vector and mock the query embedding call. The live smoke checks use
five synthetic customer queries, not the held-out evaluation dataset.

Exact search is sufficient for the 1,753 historical examples; no approximate
vector index, reranker, or language filter is used. The similarity score is
not a calibrated confidence score or a guarantee that a historical reply is
helpful. Some semantically related threads end with generic acknowledgements,
and the source's 2017 replies are not current company policies. Response
generation and formal held-out retrieval evaluation are separate milestones.
