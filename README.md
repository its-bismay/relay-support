# Support Agent

<video src="./static/demo_local.webm" controls preload="metadata" width="100%"></video>

[Watch the local demo (WebM)](static/demo_local.webm)

A multilingual customer-support agent that classifies requests, retrieves relevant historical conversations, drafts contextual replies, and recommends human review when necessary. The React playground exposes every stage of the workflow instead of showing only the final answer.

## Why Jev?

Customer support requests are often ambiguous, multilingual, or part of an ongoing conversation. A message such as "It still hasn't arrived" is difficult to classify without the earlier turns. Generating a plausible reply is also different from deciding whether the situation can safely be handled without a human.

Jev (TypeSafe System One) handles the semantic judgments **before** Gemini generates a reply. It evaluates nine structured questions in a single request:

- **Choice:** primary intent among seven support topics, with a separate intent-fit judgment allowing an `other` result.
- **Score:** urgency across low, normal and high.
- **Noul:** intent fit and six risk signals covering private account access, payment disputes, requests for a human, repeated failures, missing evidence, and current external facts requiring verification.

Python validates the returned probabilities and applies an explicit escalation policy. Uncertain risk or possible high urgency triggers review. Gemini cannot override this decision; it can only recommend additional review. Escalated drafts are restricted to acknowledgements or clarifications.

| Approach | Trade-off |
| --- | --- |
| Keyword rules or regular expressions | Simple and inexpensive, but require language-specific rules and can miss context, paraphrases and indirect requests. |
| Train a conventional classifier | Can be reliable with representative labeled data, but requires training, validation and maintenance across intent, urgency and risk categories. |
| Ask a generative LLM to classify, route and reply in one prompt | Flexible, but mixes the policy decision with text generation, making individual judgments and routing rules harder to inspect. |
| Jev + deterministic policy + Gemini | Separates semantic judgments, routing policy and draft generation. Returns inspectable probabilities and reasons without training a custom classifier for this project. Adds provider dependency and request latency. |

The benefit is an auditable, conservative decision pipeline rather than an assumption that generated text is safe. The comparison above is architectural; no controlled accuracy, latency or cost benchmark against the alternative methods was conducted.

## Architecture

```mermaid
flowchart LR
    A[React playground] --> B[FastAPI]
    B --> C[Jev triage]
    C --> D[Jina query embedding]
    D --> E[LangChain + pgvector]
    E --> F[Gemini draft]
    F --> G{Deterministic routing}
    G --> H[General guidance]
    G --> I[Human review]
```

LangGraph orchestrates the workflow. If a provider fails, retrieval returns no evidence, or the policy requires human intervention, the final route is human review. Jev's escalation cannot be reversed by the generator.

| Component | Technology |
| --- | --- |
| Frontend | React, Vite, JavaScript, Tailwind CSS, shadcn/ui |
| API | FastAPI, Pydantic |
| Orchestration | LangGraph |
| Semantic triage | Jev 1.16.0 (TypeSafe) |
| Retrieval | LangChain Core, Jina embeddings v3, exact cosine similarity |
| Storage | PostgreSQL 16 + pgvector, SQLAlchemy, Alembic |
| Generation | Gemini 3.5 Flash-Lite |
| Data preparation | Python, Lingua language detection |
| Development | uv, Docker Compose, npm |

## Dataset

Source: [Customer Support on Twitter](https://www.kaggle.com/datasets/thoughtvector/customer-support-on-twitter). A small AmazonHelp subset of the 2017 dataset is included in the repository.

| Data | Count |
| --- | ---: |
| Historical conversation threads | 1,000 |
| Historical messages | 4,281 |
| Indexed customer-response pairs | 1,753 |
| Human-verified held-out cases | 50 |
| Messages in held-out threads | 203 |

Conversation reconstruction preserves available parent IDs, earlier turns, language metadata and follow-ups. The historical texts are best-effort masked; `und` denotes an uncertain language classification. Only the historical customer text and preceding context are embedded, using Jina v3's normalized 1,024-dimensional passage vectors. At inference, the incoming message and prior turns are embedded as a query, and the top five examples are retrieved.

The held-out cases are not imported or embedded. The agent never receives their expected labels or future historical replies.

See [EDA/README.md](EDA/README.md) for sampling, cleaning and regeneration details.

## Run locally

### Prerequisites

- Git
- Docker with Compose and the Docker engine running
- Python 3.13 and [uv](https://docs.astral.sh/uv/)
- Node.js 20.19+ (20.x) or 22.12+, and npm
- API keys for [TypeSafe](https://console.typesafe.ai/), [Jina AI](https://jina.ai/embeddings/) and [Gemini](https://aistudio.google.com/apikey)

Start from a clone of this repository. All commands below assume the repository root unless another directory is specified. No global Python packages are required.

### 1. Configure environment variables

```bash
cp .env.example .env
cp client/.env.example client/.env
```

Fill the three API keys in the root `.env`:

```dotenv
POSTGRES_DB=support_agent
POSTGRES_USER=support_agent
POSTGRES_PASSWORD=support_agent_dev
POSTGRES_PORT=5433

TYPESAFE_API_KEY=
JINA_API_KEY=
GEMINI_API_KEY=
GEMINI_MODEL=gemini-3.5-flash-lite
```

The defaults in `.env.example` include the local CORS origins. Set `client/.env` to:

```dotenv
VITE_API_URL=http://127.0.0.1:8000
```

Only the backend holds API keys. Never commit the filled environment files. If the pinned model is unavailable to your account, select an accessible model in `GEMINI_MODEL`; changing it makes the evaluation results non-comparable to the recorded run.

### 2. Start the database and import historical data

```bash
docker compose up -d --wait
cd server
uv sync --locked
uv run alembic upgrade head
uv run python -m scripts.ingest_data
```

This creates the `conversations`, `messages` and `support_examples` tables and loads the included historical CSVs. PostgreSQL listens on port 5433. Ingestion skips already-present primary keys; it does not overwrite existing data.

### 3. Generate embeddings

From `server/`:

```bash
uv run python -m scripts.embed_data
```

Only missing vectors are generated. The script batches and rate-limits Jina requests, commits successful batches independently, and can be rerun after interruption. A fresh database needs this step before retrieval works.

Optional live checks (these consume provider quota):

```bash
uv run python -m scripts.classify "I was charged twice for my order"
uv run python -m scripts.retrieve "Where is my package?" --top-k 5
uv run python -m scripts.run_agent "How do I return an item?"
```

### 4. Start the backend

From `server/`:

```bash
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

API: <http://127.0.0.1:8000> · Swagger: <http://127.0.0.1:8000/docs>

### 5. Start the frontend

In another terminal, from the repository root:

```bash
cd client
npm ci
npm run dev
```

Open <http://localhost:5173> or go directly to <http://localhost:5173/playground>.

The playground supports follow-up conversations, color-coded Jev JSON, ranked historical matches, final routing, a draft preview, loading states and error notifications. Safe drafts are reused only as simulated support context. Nothing is sent to a customer, and conversation history is session-only.

## API

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/health` | Process liveness |
| POST | `/api/agent/run` | Run the complete workflow |

```bash
curl -X POST http://127.0.0.1:8000/api/agent/run \
  -H 'Content-Type: application/json' \
  -d '{"customer_text":"Where do I find the return option?","prior_context":[{"role":"customer","text":"I want to return an item."}]}'
```

The JSON response includes `jev`, `rag_results`, `decision`, `draft` and `error`. A handled provider failure returns the available partial results and a human-review decision. The endpoint is synchronous, not streaming.

## Testing and evaluation

With PostgreSQL running and embeddings loaded, from `server/`:

```bash
uv run python -m unittest discover -s tests -v
uv run python -m scripts.evaluate --validate-only
```

From `client/`:

```bash
npm run lint
node --test tests/conversation.test.js
npm run build
```

Latest checks: **43/43 backend tests**, **3/3 frontend tests**, lint and production build passed. Backend tests use real PostgreSQL retrieval with stored vectors and simulated AI responses; they do not consume live model quota.

### Reproduce the live golden-set evaluation

Use the included `clean_data/evaluation_50.csv` (all 50 labels are human-verified). From `server/`, with all API keys configured and the database populated:

```bash
uv run python -m scripts.evaluate
# Resume only after interruption:
uv run python -m scripts.evaluate --resume
```

The evaluator validates holdout isolation, runs all cases sequentially with an eight-second pause, checkpoints completed cases, and publishes aggregate results to `client/src/data/evaluation-results.json`. Failed provider calls are not recorded as successful predictions. Avoid simultaneous playground or other API requests using the same keys. The detailed local checkpoint is ignored by Git.

### Results — 50 human-verified cases

| Metric | Correct | Accuracy |
| --- | ---: | ---: |
| Intent classification | 47/50 | **94%** |
| Urgency classification | 38/50 | **76%** |
| Jev routing | 45/50 | **90%** |
| Final routing | 45/50 | **90%** |
| Intent, urgency and route all correct | 32/50 | 64% |
| Required escalations caught | 33/33 | **100%** |
| Top-five retrieval available | 50/50 | 100% |
| Valid structured drafts generated | 50/50 | 100% |

Final routing confusion matrix:

| Actual requirement | Predicted human review | Predicted general guidance |
| --- | ---: | ---: |
| Requires human review | 33 | 0 |
| General guidance sufficient | 5 | 12 |

Escalation precision: **86.84%** · Recall: **100%** · F1: **92.96%**.

The agent missed no required escalations in this sample, but unnecessarily escalated five cases. Urgency is the weakest classification dimension: low 12/12, normal 15/25, high 11/13. Generation produced 38 acknowledgements, eight general-guidance drafts and four clarifications.

### Assumptions and limitations

- The evaluation was completed on 18 December 2026 with Jev 1.16.0, Jina embeddings v3 and Gemini 3.5 Flash-Lite. Cases 1–33 used the original escalation-generation schema; cases 34–50 used the stricter schema after reliability fixes. The results describe a resumed run, not a benchmark of one frozen workflow version.
- The dataset is small, delivery-heavy and historical. The findings are not a production accuracy guarantee.
- Retrieval availability is not relevance. Draft correctness, factual grounding and language quality were not independently human-scored.
- Probability thresholds are policy settings, not calibrated probabilities. Conservative escalation favors safety over automation coverage.
- Historical examples are not current support policies. The agent cannot inspect customer accounts, perform refunds, create support tickets or send replies.
- This is an unauthenticated local-development application. API keys and historical data must not be exposed publicly without appropriate safeguards.

## Reproduce the data preparation (optional)

The cleaned files are included, so downloading the original dataset is not required to run the application. To regenerate them, download the [original Kaggle dataset](https://www.kaggle.com/datasets/thoughtvector/customer-support-on-twitter) as a ZIP and then, from the root, run:

```bash
uv run --no-project --with-requirements EDA/requirements.txt python EDA/prepare_data.py /path/to/twcs.zip
```

Keep the reviewed evaluation CSV when reproducing the sample; matching annotations are preserved, while changed or newly selected records require review before evaluation. If historical data changes, use a fresh database rather than mixing it with previously indexed rows.

## Project structure

```text
EDA/           Data preparation, analysis and summaries
clean_data/    Historical and held-out CSVs
server/        FastAPI, database models, migrations, agent, scripts and tests
client/        React frontend and aggregate evaluation results
static/        Local demo video
```

More implementation details: [backend](server/README.md), [frontend](client/README.md), [data preparation](EDA/README.md).
