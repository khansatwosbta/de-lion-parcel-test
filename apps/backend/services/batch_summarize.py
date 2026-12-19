import csv
import re
import threading
import time
from pathlib import Path
from urllib.parse import quote

import httpx
import uvicorn
from loguru import logger

from backend.services.config import BackendSettings

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def _natural_sort_key(path: Path) -> tuple[str, int, str]:
    match = re.search(r"(\d+)", path.stem)
    if match:
        prefix = path.stem[: match.start()].lower()
        return (prefix, int(match.group(1)), path.name.lower())
    return (path.stem.lower(), 0, path.name.lower())


def _is_api_healthy(base_url: str) -> bool:
    try:
        res = httpx.get(f"{base_url.rstrip('/')}/health", timeout=2.0)
        return res.status_code == 200
    except httpx.HTTPError:
        return False


def _start_embedded_server(host: str, port: int) -> uvicorn.Server:
    from backend.main import create_app

    config = uvicorn.Config(create_app(), host=host, port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    for _ in range(50):
        if _is_api_healthy(base_url):
            return server
        time.sleep(0.1)
    raise RuntimeError("Embedded FastAPI server failed to start in time")


def summarize_dataset(settings: BackendSettings, api_base_url: str | None = None) -> Path:
    image_dir = settings.image_dir_path
    if not image_dir.exists():
        raise FileNotFoundError(f"Image dataset directory not found: {image_dir}")

    images = sorted(
        [p for p in image_dir.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS],
        key=_natural_sort_key,
    )
    if not images:
        raise FileNotFoundError(f"No images found in {image_dir}")

    base_url = (api_base_url or settings.api_base_url).rstrip("/")
    embedded_server: uvicorn.Server | None = None

    if not _is_api_healthy(base_url):
        logger.info(f"API not reachable at {base_url}; starting embedded server on port {settings.port}")
        embedded_server = _start_embedded_server("127.0.0.1", settings.port)
        base_url = f"http://localhost:{settings.port}"

    output_csv = settings.output_csv_path
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, str]] = []

    try:
        with httpx.Client(timeout=120.0) as client:
            for img_path in images:
                image_url = f"{base_url}/images/{quote(img_path.name)}"
                try:
                    resp = client.post(f"{base_url}/analyze", json={"image_url": image_url})
                    resp.raise_for_status()
                    result_text = resp.json()["result"]
                    status = "blur" if result_text == "blur" else "clear"
                except (httpx.HTTPError, KeyError, ValueError) as exc:
                    logger.error(f"Failed analyzing {img_path.name}: {exc}")
                    status = "error"
                    result_text = str(exc)

                rows.append(
                    {
                        "image_name": img_path.name,
                        "image_url": image_url,
                        "status": status,
                        "result": result_text,
                    }
                )
                logger.info(f"{img_path.name} -> [{status}] {result_text[:80]}")
    finally:
        if embedded_server is not None:
            embedded_server.should_exit = True

    with output_csv.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["image_name", "image_url", "status", "result"])
        writer.writeheader()
        writer.writerows(rows)

    logger.info(f"Wrote {len(rows)} image summaries to {output_csv}")
    return output_csv
