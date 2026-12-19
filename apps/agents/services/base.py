import os
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

from agno.agent import Agent
from agno.models.litellm import LiteLLM
from dotenv import load_dotenv
from loguru import logger
from pydantic import BaseModel

AGENTS_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(AGENTS_ROOT / ".env")


class BaseAgent(ABC):
    def __init__(
        self,
        agent_name: str,
        instructions: str = "",
        output_schema: type[BaseModel] | None = None,
        use_json_mode: bool = False,
        markdown: bool = False,
        tools: list[Any] | None = None,
    ):
        self.agent_name = agent_name
        self.model = self._build_model()
        self.output_schema = output_schema

        agent_kwargs: dict[str, Any] = {
            "name": agent_name,
            "model": self.model,
            "instructions": instructions,
            "markdown": markdown,
            "tools": tools or [],
        }
        if output_schema is not None:
            agent_kwargs["output_schema"] = output_schema
            agent_kwargs["use_json_mode"] = use_json_mode

        self.agent = Agent(**agent_kwargs)
        logger.info(f"Initialized {agent_name} using model: {self._model_name()}")

    def _model_name(self) -> str:
        return os.getenv("AGENTS_LITELLM_MODEL_NAME", "deepseek/deepseek-v4.1-flash")

    @staticmethod
    def _normalize_base_url(url: str | None) -> str | None:
        if not url:
            return None
        url = url.strip()
        if not url.startswith(("http://", "https://")):
            return f"http://{url}"
        return url

    def _build_model(self) -> LiteLLM:
        return LiteLLM(
            id=self._model_name(),
            api_key=os.getenv("AGENTS_LITELLM_API_KEY") or None,
            api_base=self._normalize_base_url(os.getenv("AGENTS_LITELLM_BASE_URL")),
        )

    @abstractmethod
    async def run(self, *args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError

    def get_metadata(self) -> dict[str, Any]:
        return {
            "name": self.agent_name,
            "model": self._model_name(),
            "temperature": getattr(self.model, "temperature", None),
            "max_tokens": getattr(self.model, "max_tokens", None),
        }
