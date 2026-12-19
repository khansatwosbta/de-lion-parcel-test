import os
from typing import Any

from agno.agent import Agent
from agno.media import Image
from agno.models.litellm import LiteLLM
from loguru import logger

from agents.services.base import BaseAgent

IMAGE_DESCRIBER_INSTRUCTIONS = (
    "You are an accurate visual analysis assistant. "
    "Describe the visible content of the provided image clearly and concisely in 1-2 plain English sentences. "
    "Do not use markdown formatting, bullet points, or speculation."
)


def _is_error_response(res: Any) -> bool:
    if res is None:
        return True
    status = getattr(res, "status", None)
    if status and "error" in str(status).lower():
        return True
    content = str(getattr(res, "content", "") or "")
    if not content.strip():
        return True
    return "RateLimitError" in content or "litellm." in content


class ImageDescriberAgent(BaseAgent):
    def __init__(self) -> None:
        super().__init__(
            agent_name="Image Describer Agent",
            instructions=IMAGE_DESCRIBER_INSTRUCTIONS,
            output_schema=None,
            use_json_mode=False,
            markdown=False,
        )

    async def run(self, image_bytes: bytes, mime_type: str = "image/jpeg") -> str:
        image_format = mime_type.split("/")[-1].lower()
        if image_format == "jpg":
            image_format = "jpeg"
        image_input = Image(content=image_bytes, format=image_format, mime_type=mime_type)
        prompt = "Describe the content of this image concisely in plain text."

        try:
            response = await self.agent.arun(prompt, images=[image_input])
        except Exception as exc:
            response = None
            logger.warning(f"Primary vision model failed with exception: {exc}")

        if _is_error_response(response):
            err_detail = getattr(response, "content", "Exception") if response else "Exception"
            fallback_name = os.getenv("AGENTS_FALLBACK_MODEL_NAME", "openai/gpt-4o-mini")
            logger.warning(f"Primary model failed ({err_detail}). Falling back to {fallback_name}")

            fallback_model = LiteLLM(
                id=fallback_name,
                api_key=os.getenv("AGENTS_FALLBACK_API_KEY") or os.getenv("AGENTS_LITELLM_API_KEY") or None,
                api_base=self._normalize_base_url(
                    os.getenv("AGENTS_FALLBACK_BASE_URL") or os.getenv("AGENTS_LITELLM_BASE_URL")
                ),
            )
            fallback_agent = Agent(
                name=f"{self.agent_name}_fallback",
                model=fallback_model,
                instructions=self.agent.instructions,
                markdown=False,
            )
            try:
                response = await fallback_agent.arun(prompt, images=[image_input])
            except Exception as exc:
                response = None
                logger.error(f"Fallback vision model failed with exception: {exc}")

            if _is_error_response(response):
                err = getattr(response, "content", "Unknown fallback error") if response else "Unknown fallback error"
                raise RuntimeError(f"All vision models failed: {err}")

        return str(response.content).strip()
