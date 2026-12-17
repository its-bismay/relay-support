# Database setup

Database setup uses SQLAlchemy models, an Alembic migration, and historical
CSV ingestion. These steps do not require FastAPI or AI credentials.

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
and the source's 2017 replies are not current company policies. Formal held-out retrieval evaluation remains a separate milestone.

## Jev ticket triage

The TypeSafe key is configured in the ignored root `.env`:

```dotenv
TYPESAFE_API_KEY=
```

The implementation calls TypeSafe's System One HTTP API through the existing
HTTPX client. It pins `jev-1.16.0` and sends the current customer message,
earlier customer/support turns and all nine structured questions in one
request. No custom model or dashboard-side intent setup is required.

From `server/`:

```sh
uv run python -m scripts.classify "I was charged twice for my order"
uv run python -m unittest discover -s tests -v
uv run python -m scripts.check_jev --suite followup
```

`classify` supports the same optional `--context` JSON file as retrieval.
The live smoke command uses the API key and sends only synthetic messages;
it makes one request per selected test case. To cap requests use `--limit`.

### Intent and urgency taxonomy

- Choice options: `delivery`, `order`, `prime_digital`, `refund_return`,
  `payment`, `account`, `product_issue`. A separate intent-fit Noul and
  probability threshold allow the application to return `other`.
- Score rubric: `low`, `normal`, `high`. Use the most probable rubric level
  and prefer the higher level on ties.
- Nouls detect private account/order access needs, payment disputes, explicit
  requests for a human, repeated unresolved attempts, missing essential
  referenced evidence and specific current facts needing verification.

Python applies deterministic escalation rules. High or potentially high
urgency, uncertain intent or any positive/uncertain risk judgment requires
human review. The initial probability boundaries are 0.30 and 0.70 for Nouls,
and 0.60 for the selected intent. They are starting policy values, not
thresholds calibrated on the 50-example held-out dataset. `auto_handle` means
safe draft, clarification or general guidance only; it does not send a reply
or perform an order/account action.

Requests are sequential with a two-second minimum interval. API errors
(including rate limits), invalid responses and missing answers raise
`JevAPIError` requiring human review, rather than permitting automation.
Check the current organization limits at
[TypeSafe Console](https://console.typesafe.ai/rate-limits).

### Synthetic testing

The test fixtures retain the synthetic cases, exact shared questions and
state, raw structured answers and routing outcomes. The first 12-case trial
matched 10 intents, 11 urgency labels and 10 routing labels. After clarifying
the evidence and intent-fit judgments, the seven-case follow-up matched seven
intents, six urgency labels and six routing labels. Four of those cases were
new. A product compatibility question was conservatively escalated and a
seller verification request was classified as normal rather than low urgency.

These are smoke checks, not a production accuracy estimate. The 50 held-out
evaluation records were not sent to TypeSafe. All eight policy/response unit
tests and three existing retrieval tests pass.

## Support agent workflow

Set `GEMINI_API_KEY` and your chosen `GEMINI_MODEL` in the root `.env`.
The default model is `gemini-3.5-flash-lite`. With PostgreSQL running and
historical embeddings loaded, run from `server/`:

```sh
uv sync --locked
uv run python -m scripts.run_agent "How do I return an item?"
uv run python -m scripts.run_agent "Where is that option?" --context context.json
uv run python -m unittest discover -s tests -v
```

LangGraph runs Jev triage, LangChain/pgvector retrieval (top five), Gemini
structured draft generation, and deterministic final routing. Gemini receives
the current conversation and retrieved historical excerpts, so only use
data you are permitted to send to those providers. Historical source citations
are validated against the retrieved documents; this does not establish that
the draft is factually correct or that a 2017 example reflects current policy.

Jev escalation cannot be overridden by Gemini. Gemini can recommend additional
human review. Missing retrieval results or service failures also escalate.
An escalated result may include a safe draft for human review. Neither route
sends a message or actually creates a human support ticket. The graph has no
persistent memory: pass prior conversation turns explicitly using the same
context JSON format as retrieval.

Gemini calls are sequential with a two-second minimum interval per client,
and errors are not automatically retried. The 50 held-out evaluation examples
have not been used for this integration.
