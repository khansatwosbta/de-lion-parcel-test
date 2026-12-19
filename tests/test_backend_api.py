from pathlib import Path

from backend.controller import routes
from backend.main import create_app
from backend.services.blur_detector import compute_blur_metrics
from backend.services.config import get_backend_settings
from fastapi.testclient import TestClient

DATASET_DIR = get_backend_settings().image_dir_path


class FakeDescriberAgent:
    def __init__(self) -> None:
        self.calls = 0

    async def run(self, image_bytes: bytes, mime_type: str = "image/jpeg") -> str:
        self.calls += 1
        return "A clear street scene with buildings and a paved road."


def test_blur_detection_on_dataset() -> None:
    blurred = {"Gambar6.jpg", "Gambar9.jpg"}
    clear = {
        "Gambar1.jpg",
        "Gambar2.jpg",
        "Gambar3.jpg",
        "Gambar4.jpg",
        "Gambar5.jpg",
        "Gambar7.jpg",
        "Gambar8.jpg",
        "Gambar10.jpg",
        "Gambar11.jpg",
    }

    for name in blurred:
        metrics = compute_blur_metrics((DATASET_DIR / name).read_bytes(), threshold=25.0)
        assert metrics.is_blurred is True, f"Expected {name} to be blurred, got score={metrics.score}"

    for name in clear:
        metrics = compute_blur_metrics((DATASET_DIR / name).read_bytes(), threshold=25.0)
        assert metrics.is_blurred is False, f"Expected {name} to be clear, got score={metrics.score}"


def test_analyze_endpoint_blurred_and_clear(monkeypatch) -> None:
    app = create_app()
    fake_agent = FakeDescriberAgent()
    app.dependency_overrides[routes.get_describer_agent] = lambda: fake_agent

    async def fake_fetch(image_url: str, timeout: float = 30.0) -> tuple[bytes, str]:
        filename = Path(image_url).name
        return (DATASET_DIR / filename).read_bytes(), "image/jpeg"

    monkeypatch.setattr(routes, "fetch_image", fake_fetch)

    client = TestClient(app)

    res_blur = client.post("/analyze", json={"image_url": "http://localhost:8000/images/Gambar6.jpg"})
    assert res_blur.status_code == 200
    assert res_blur.json() == {"result": "blur"}
    assert fake_agent.calls == 0

    res_clear = client.post("/analyze", json={"image_url": "http://localhost:8000/images/Gambar2.jpg"})
    assert res_clear.status_code == 200
    assert res_clear.json() == {"result": "A clear street scene with buildings and a paved road."}
    assert fake_agent.calls == 1


def test_static_images_and_health() -> None:
    client = TestClient(create_app())
    assert client.get("/health").status_code == 200

    img_res = client.get("/images/Gambar1.jpg")
    assert img_res.status_code == 200
    assert len(img_res.content) > 1000
