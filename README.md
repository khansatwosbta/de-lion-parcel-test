# Lion Parcel Data Engineer Assessment

A Dockerized multi-service Python solution managed with `uv` covering both parts of the Data Engineer Assessment using a **single root `Dockerfile`** (dispatched via runtime args) and a `docker-compose.yml` stack with local disk volume persistence.

## Project Structure

```text
.
├── Dockerfile                          # Single Dockerfile for Part 1 (Airflow/ELT) & Part 2 (API)
├── docker-compose.yml                  # Runs PostgreSQL, Airflow UI, and FastAPI backend
├── entrypoint.sh                       # Mode dispatcher (airflow | engine | backend | summarize)
├── pyproject.toml                      # uv dependency management
├── apps/
│   ├── engine/                         # Part 1: Hourly ELT (PostgreSQL -> Airflow -> DuckDB)
│   │   ├── main.py
│   │   ├── .env.example
│   │   ├── controller/cli.py
│   │   ├── dags/retail_transactions_etl.py
│   │   ├── services/
│   │   └── sql/
│   ├── agents/                         # Part 2: Vision LLM Agent (Agno + LiteLLM)
│   │   ├── main.py
│   │   ├── .env.example                # Contains AGENTS_LITELLM_API_KEY & model config
│   │   └── services/
│   ├── backend/                        # Part 2: FastAPI Blur Detection + Vision API + CSV Runner
│   │   ├── main.py
│   │   ├── .env.example
│   │   ├── controller/routes.py
│   │   └── services/
│   └── data/
│       └── Number 2_ Image Dataset/    # Provided 11 test images (Gambar1.jpg - Gambar11.jpg)
├── tests/                              # Automated pytest suite
└── volumes/                            # Mounted local disk volume (/app/volumes)
    ├── db/warehouse.duckdb             # Persisted DuckDB Data Warehouse
    ├── etl_staging/                    # Persisted hourly CSV staging snapshots
    ├── airflow/                        # Airflow metadata DB & logs
    └── output/image_summary.csv        # Generated Part 2 summary CSV
```

---

## Architecture & Soft-Delete Sync

### Part 1 — Hourly ELT (`apps/engine/`)
- **Source Database**: PostgreSQL 16 (`retail_db`, table `public.retail_transactions`) matching the required 8 columns (`id`, `customer_id`, `last_status`, `pos_origin`, `pos_destination`, `created_at`, `updated_at`, `deleted_at`) with indexes on `updated_at` and `deleted_at`.
- **Data Warehouse**: DuckDB (`volumes/db/warehouse.duckdb`) storing `dwh.retail_transactions`, `dwh.etl_watermarks`, and BI views (`dwh.v_retail_transactions_active`, `dwh.v_retail_transactions_audit`, `dwh.v_retail_transactions_hourly_summary`).
- **Soft-Delete Synchronization**:
  - Incremental extract filters on `GREATEST(updated_at, COALESCE(deleted_at, updated_at))` over `(watermark - lookback, window_end]`, capturing soft-deletes even when `updated_at` is not bumped.
  - Atomic DuckDB `INSERT ... ON CONFLICT (id) DO UPDATE` preserves deleted rows with their `deleted_at` timestamps for historical/auditing queries and guarantees idempotent re-runs.
  - Scheduled `@hourly` (`0 * * * *`) in Apache Airflow (`retail_transactions_hourly_etl`), plus a manual `simulate_retail_transactions_activity` DAG.

### Part 2 — Blur Detection & Vision API (`apps/agents/` + `apps/backend/`)
- **Blur Detection**: Resizes to max 800px, applies 3×3 Gaussian denoise to suppress high-ISO night grain, and checks Variance of Laplacian (`BACKEND_BLUR_THRESHOLD=25.0`, calibrated across `Gambar1.jpg`–`Gambar11.jpg`).
- **Vision Agent**: `Agno` + `LiteLLM` (`BaseAgent` → `ImageDescriberAgent`) defaulting to `deepseek/deepseek-v4.1-flash` with fallback support (`AGENTS_FALLBACK_MODEL_NAME`).
- **Endpoints**: `POST /analyze`, `GET /images/{filename}`, `GET /health`, `GET /docs`.

---

## Quick Start (Docker Compose)

### 1. Configure Environment Files

```bash
cp apps/engine/.env.example apps/engine/.env
cp apps/backend/.env.example apps/backend/.env
cp apps/agents/.env.example apps/agents/.env
```

Set your LLM credentials in `apps/agents/.env`:

```env
AGENTS_LITELLM_MODEL_NAME=deepseek/deepseek-v4.1-flash
AGENTS_LITELLM_API_KEY=<your_api_key>
AGENTS_LITELLM_BASE_URL=<your_provider_base_url>
AGENTS_FALLBACK_MODEL_NAME=openai/gpt-4o-mini
AGENTS_FALLBACK_API_KEY=
AGENTS_FALLBACK_BASE_URL=
```

### 2. Start All Services

```bash
docker compose up -d --build
```

This starts PostgreSQL (`:5432`), Airflow UI + hourly scheduler (`:8080`), and the FastAPI backend (`:8000`)—all built from the single root `Dockerfile`.

---

## Service Access & DBeaver Credentials

### Airflow UI
- **URL**: `http://localhost:8080`
- **Username**: `admin`
- **Password**: `admin`
- **DAGs**: `retail_transactions_hourly_etl` (`0 * * * *`), `simulate_retail_transactions_activity` (manual)

### PostgreSQL (Source OLTP) in DBeaver
- **Driver**: PostgreSQL
- **Host**: `localhost`
- **Port**: `5432`
- **Database**: `retail_db`
- **Username**: `lparcel`
- **Password**: `lparcel`
- **Table**: `public.retail_transactions`

### DuckDB (Data Warehouse) in DBeaver
- **Driver**: DuckDB
- **Path**: `<repo-path>/volumes/db/warehouse.duckdb`
- **Auth**: None (file-based)
- **Tip**: Under Driver Properties, set `access_mode = READ_ONLY` if inspecting while Airflow is running `sync`.
- **Tables & Views**: `dwh.retail_transactions`, `dwh.v_retail_transactions_active`, `dwh.v_retail_transactions_audit`, `dwh.v_retail_transactions_hourly_summary`, `dwh.etl_watermarks`

---

## Running Tasks via Container Args

```bash
# Part 1 — Trigger simulation / sync / validation manually
docker compose exec airflow /app/entrypoint.sh engine simulate --new 20 --update 15 --soft-delete 10
docker compose exec airflow /app/entrypoint.sh engine sync
docker compose exec airflow /app/entrypoint.sh engine validate

# Part 2 — Test FastAPI endpoint
curl -X POST http://localhost:8000/analyze \
  -H "Content-Type: application/json" \
  -d '{"image_url": "http://localhost:8000/images/Gambar6.jpg"}'

curl -X POST http://localhost:8000/analyze \
  -H "Content-Type: application/json" \
  -d '{"image_url": "http://localhost:8000/images/Gambar2.jpg"}'

# Part 2 — Generate CSV summary across all 11 images -> volumes/output/image_summary.csv
docker compose exec backend /app/entrypoint.sh summarize
```

---

## Local Development & Testing (`uv`)

```bash
uv sync
uv run ruff check apps tests
uv run pytest -v
```
