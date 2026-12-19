#!/usr/bin/env bash
set -euo pipefail

MODE="${1:-help}"
shift || true

mkdir -p /app/volumes/db /app/volumes/etl_staging /app/volumes/output /app/volumes/airflow

case "$MODE" in
  airflow)
    /app/.venv/bin/python -m engine.main seed --if-empty
    airflow db migrate
    airflow users create \
      --username "${AIRFLOW_ADMIN_USER:-admin}" \
      --password "${AIRFLOW_ADMIN_PASSWORD:-admin}" \
      --firstname Admin \
      --lastname User \
      --role Admin \
      --email admin@lionparcel.local >/dev/null 2>&1 || true
    airflow scheduler &
    exec airflow webserver
    ;;
  engine)
    exec /app/.venv/bin/python -m engine.main "$@"
    ;;
  backend|api)
    exec /app/.venv/bin/python -m backend.main serve "$@"
    ;;
  summarize)
    exec /app/.venv/bin/python -m backend.main summarize "$@"
    ;;
  agent)
    exec /app/.venv/bin/python -m agents.main "$@"
    ;;
  *)
    cat <<'EOF'
Usage: docker run [OPTIONS] <image> <mode> [args...]

Modes:
  airflow              Start Apache Airflow UI (:8080) & hourly ELT scheduler
  engine <cmd>         Run Part 1 ELT CLI (init-db | seed | simulate | sync | validate)
  backend              Start Part 2 FastAPI server (:8000, Swagger on /docs)
  summarize            Run Part 2 batch CSV summary across the 11 dataset images
  agent <image_path>   Run Vision Describer Agent directly on a local image
EOF
    ;;
esac
