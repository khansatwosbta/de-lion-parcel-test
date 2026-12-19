import argparse
import json

from engine.services.config import get_engine_settings
from engine.services.db import init_databases
from engine.services.dummy_generator import seed_initial_data, simulate_hourly_changes
from engine.services.etl_pipeline import run_full_sync, validate_sync


def run_cli(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Lion Parcel Retail Transactions ELT Engine")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("init-db", help="Initialize PostgreSQL source DB and DuckDB warehouse")

    seed_parser = subparsers.add_parser("seed", help="Seed initial dummy retail transactions")
    seed_parser.add_argument("--count", type=int, default=None, help="Number of rows to insert")
    seed_parser.add_argument("--if-empty", action="store_true", help="Seed only if table is empty")

    sim_parser = subparsers.add_parser("simulate", help="Simulate inserts, updates, and soft-deletes")
    sim_parser.add_argument("--new", type=int, default=20)
    sim_parser.add_argument("--update", type=int, default=15)
    sim_parser.add_argument("--soft-delete", type=int, default=10)

    sync_parser = subparsers.add_parser("sync", help="Run incremental ELT sync to DuckDB")
    sync_parser.add_argument("--run-id", type=str, default=None)

    subparsers.add_parser("validate", help="Validate row and soft-delete parity between source and DWH")

    args = parser.parse_args(argv)
    settings = get_engine_settings()

    if args.command == "init-db":
        init_databases(settings)
        print(json.dumps({"status": "initialized", "source": settings.source_db_url, "dwh": str(settings.dwh_db)}))
    elif args.command == "seed":
        print(json.dumps(seed_initial_data(settings, count=args.count, if_empty=args.if_empty), indent=2))
    elif args.command == "simulate":
        result = simulate_hourly_changes(
            settings,
            new_count=args.new,
            update_count=args.update,
            soft_delete_count=args.soft_delete,
        )
        print(json.dumps(result, indent=2))
    elif args.command == "sync":
        print(json.dumps(run_full_sync(settings, run_id=args.run_id), indent=2))
    elif args.command == "validate":
        print(json.dumps(validate_sync(settings), indent=2))
