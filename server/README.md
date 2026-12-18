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

Requests are sequential with an eight-second minimum interval. HTTP 502, 503, 504 and 529 receive at most two retries with 15/30-second backoff (or a longer Retry-After up to 120 seconds). Persistent or other API errors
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

Jev escalation cannot be overridden by Gemini. Escalated requests use a restricted Gemini response schema (acknowledgement or clarification only), and retrieved historical excerpts remain available to the reviewer instead of being sent to Gemini. Gemini can recommend additional
human review. Missing retrieval results or service failures also escalate.
An escalated result may include a safe draft for human review. Neither route
sends a message or actually creates a human support ticket. The graph has no
persistent memory: pass prior conversation turns explicitly using the same
context JSON format as retrieval.

Gemini calls are sequential with an eight-second minimum interval per client. Invalid structured drafts may be retried once; truncated drafts get a larger token budget on retry. HTTP errors and blocked generations are not retried. The 50 held-out evaluation examples
have not been used for this integration.

## FastAPI

From `server/`, with the configured keys and PostgreSQL running:

```sh
uv sync --locked
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Swagger UI: http://127.0.0.1:8000/docs

| Endpoint | Purpose |
|---|---|
| GET /health | Process liveness (no database or provider calls) |
| POST /api/agent/run | Run the full agent workflow and return UI-ready results |

Example request:

```json
{
  "customer_text": "Where do I find that option?",
  "prior_context": [
    {"role": "customer", "text": "I want to return a product."},
    {"role": "support", "text": "Look for the order in your account."}
  ]
}
```

The POST runs the workflow once and returns:

- `jev`: model, intent, urgency, triage action, reasons, all normalized
  judgment probabilities and token usage.
- `rag_results`: up to five ranked historical examples with cosine similarity,
  source IDs (strings), customer/support texts, context excerpt, language and
  date metadata, and whether the draft cited the example.
- `decision`: final action (`auto_handle` or `escalate`), human-review flag,
  and reasons. Use this rather than the initial Jev action for final routing.
- `draft`: reply, kind, cited source IDs and Gemini's review flag/reason.
- `error`: null or the failed stage and message. A handled provider failure
  returns HTTP 200 with an escalation decision and any available partial
  results; invalid requests return HTTP 422.

The UI should wait for the single JSON response; this is not a streaming API.
Conversation history is provided by the caller for each request (at most 50
prior turns, 8,000 characters per message and 24,000 UTF-8 bytes in total).
Local frontend origins on ports 5173 and 3000 are allowed; override the
`CORS_ORIGINS` JSON array in the root .env if needed.

Use one server worker to preserve shared rate limiting. Concurrent workflow
requests are serialized. This is an unauthenticated local development API;
do not expose it publicly: historical texts are only best-effort masked.
No replies are sent, human tickets created, or new conversations persisted.

## Golden-set evaluation

Export the reviewed Numbers sheet as `clean_data/evaluation_50.csv` (all 50
`label_status` values must be `human_verified`). The held-out threads must
remain outside the historical database.

From `server/`, stop other live agent requests to share the provider quota:

```sh
uv run python -m scripts.evaluate --validate-only
uv run python -m scripts.evaluate
# Only after an interrupted run, using the same CSV and models:
uv run python -m scripts.evaluate --resume
```

This uses the live Jev, Jina, PostgreSQL and Gemini workflow with the existing
prior context, never the historical answer or expected labels. Each case runs
sequentially with an eight-second pause (minimum seven seconds) and the existing client rate limits. Keep other requests using the same API keys stopped so the provider quota is not shared. A quick resume waits for the previous minute-long quota window to expire.
Provider failures stop the evaluation rather than being counted as correct
escalations. The checkpoint contains only labels, predictions, counts and IDs;
the homepage receives aggregate metrics automatically. Scores are published
only when all 50 runs succeed. Intent, urgency and action use exact label
matches. Top-five availability is not retrieval relevance; draft quality
and factual correctness still require human review.

### Completed evaluation (50 reviewed cases, 18 December 2026)

| Metric | Result |
| --- | ---: |
| Intent accuracy | 47/50 (94%) |
| Urgency accuracy | 38/50 (76%) |
| Jev routing accuracy | 45/50 (90%) |
| Final routing accuracy | 45/50 (90%) |
| Required escalations caught | 33/33 (100%) |
| Escalation precision | 33/38 (86.84%) |
| Escalation F1 | 92.96% |
| Correct intent, urgency and final route together | 32/50 (64%) |
| Top-five retrieval available | 50/50 |
| Valid structured drafts | 50/50 |

Five unnecessary escalations and zero missed escalations were observed.
Urgency was the weakest classification dimension (12 errors). The run was
resumed after provider failures and reliability fixes: cases 1–33 used the
original generation schema; cases 34–50 used a restricted escalation schema.
The models and reviewed labels were unchanged. These are descriptive results
for this 50-case run, not a production accuracy guarantee or a fresh
evaluation of a single frozen workflow version. Retrieval relevance and
reply quality were not independently judged. The aggregate report is
`client/src/data/evaluation-results.json`; the detailed local checkpoint is
ignored by Git.
