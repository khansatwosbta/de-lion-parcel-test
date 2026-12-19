import argparse

import uvicorn
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from backend.controller.routes import router
from backend.services.batch_summarize import summarize_dataset
from backend.services.config import get_backend_settings


def create_app() -> FastAPI:
    settings = get_backend_settings()
    app = FastAPI(
        title="Lion Parcel Image Blur & Description API",
        version="1.0.0",
    )
    app.include_router(router)

    if settings.image_dir_path.exists():
        app.mount(
            "/images",
            StaticFiles(directory=str(settings.image_dir_path)),
            name="images",
        )
    return app


app = create_app()


def run_cli(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Lion Parcel Image Analysis Backend")
    subparsers = parser.add_subparsers(dest="command", required=True)

    serve_parser = subparsers.add_parser("serve", help="Run the FastAPI HTTP server")
    serve_parser.add_argument("--host", type=str, default=None)
    serve_parser.add_argument("--port", type=int, default=None)

    sum_parser = subparsers.add_parser("summarize", help="Summarize dataset images into CSV")
    sum_parser.add_argument("--api-url", type=str, default=None)

    args = parser.parse_args(argv)
    settings = get_backend_settings()

    if args.command == "serve":
        uvicorn.run(
            "backend.main:app",
            host=args.host or settings.host,
            port=args.port or settings.port,
        )
    elif args.command == "summarize":
        output = summarize_dataset(settings, api_base_url=args.api_url)
        print(f"Summary CSV written to: {output}")


if __name__ == "__main__":
    run_cli()
