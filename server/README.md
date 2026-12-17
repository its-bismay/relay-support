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
