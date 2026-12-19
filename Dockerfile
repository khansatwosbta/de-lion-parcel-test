FROM apache/airflow:2.10.4-python3.11

USER root

COPY --from=ghcr.io/astral-sh/uv:0.10.9 /uv /usr/local/bin/uv

RUN apt-get update && apt-get install -y --no-install-recommends \
    libglib2.0-0 \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
RUN mkdir -p /app/volumes/db /app/volumes/etl_staging /app/volumes/output /app/volumes/airflow \
    && chown -R airflow:root /app

USER airflow

COPY --chown=airflow:root pyproject.toml uv.lock .python-version /app/

RUN UV_CACHE_DIR=/tmp/uv-cache uv sync --frozen --no-dev

RUN UV_CACHE_DIR=/tmp/uv-cache uv pip install \
    --target /home/airflow/.local/lib/python3.11/site-packages \
    duckdb faker "psycopg[binary]" pydantic-settings loguru python-dotenv \
    && rm -rf /tmp/uv-cache

COPY --chown=airflow:root apps /app/apps
COPY --chown=airflow:root entrypoint.sh /app/entrypoint.sh

USER root
RUN sed -i 's/\r$//' /app/entrypoint.sh && chmod +x /app/entrypoint.sh
USER airflow

ENV PYTHONPATH=/app/apps \
    LITELLM_LOCAL_MODEL_COST_MAP=True \
    AIRFLOW_HOME=/app/volumes/airflow \
    AIRFLOW__CORE__DAGS_FOLDER=/app/apps/engine/dags \
    AIRFLOW__CORE__LOAD_EXAMPLES=False \
    AIRFLOW__CORE__EXECUTOR=SequentialExecutor \
    AIRFLOW__DATABASE__SQL_ALCHEMY_CONN=sqlite:////app/volumes/airflow/airflow.db \
    AIRFLOW__WEBSERVER__WEB_SERVER_PORT=8080

EXPOSE 8000 8080

ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["help"]
