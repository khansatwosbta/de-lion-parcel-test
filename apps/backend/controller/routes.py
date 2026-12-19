from typing import Annotated

import httpx
from agents.services.image_describer import ImageDescriberAgent
from fastapi import APIRouter, Depends, HTTPException
from loguru import logger
from pydantic import BaseModel, Field

from backend.services.blur_detector import compute_blur_metrics
from backend.services.config import BackendSettings, get_backend_settings
from backend.services.image_fetcher import fetch_image

router = APIRouter()

_describer_agent: ImageDescriberAgent | None = None


def get_describer_agent() -> ImageDescriberAgent:
    global _describer_agent
    if _describer_agent is None:
        _describer_agent = ImageDescriberAgent()
    return _describer_agent


class AnalyzeImageRequest(BaseModel):
    image_url: str = Field(..., examples=["http://localhost:8000/images/Gambar1.jpg"])


class AnalyzeImageResponse(BaseModel):
    result: str


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.post("/analyze", response_model=AnalyzeImageResponse)
async def analyze_image(
    payload: AnalyzeImageRequest,
    settings: Annotated[BackendSettings, Depends(get_backend_settings)],
    describer: Annotated[ImageDescriberAgent, Depends(get_describer_agent)],
) -> AnalyzeImageResponse:
    try:
        image_bytes, mime_type = await fetch_image(payload.image_url, timeout=settings.http_timeout)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=400, detail=f"Failed to fetch image_url: {exc}") from exc

    try:
        metrics = compute_blur_metrics(image_bytes, threshold=settings.blur_threshold)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    logger.info(f"Blur check url={payload.image_url} score={metrics.score} blurred={metrics.is_blurred}")

    if metrics.is_blurred:
        return AnalyzeImageResponse(result="blur")

    try:
        description = await describer.run(image_bytes=image_bytes, mime_type=mime_type)
    except Exception as exc:
        logger.error(f"Vision description failed: {exc}")
        raise HTTPException(status_code=502, detail=f"Vision model failed: {exc}") from exc

    return AnalyzeImageResponse(result=description)
