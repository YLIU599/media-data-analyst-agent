"""LiteLLM model routing: one model string per agent role, configured by environment.

The default routes every role to Gemini 3.5 Flash on Vertex AI (global endpoint). The
critic can be pointed at a different model (MODEL_CRITIC) so that review is not done by
the model that wrote the draft; any LiteLLM provider string works. The public demo uses
DeepSeek for the critic (see docs/decisions.md).

Every agent's model is wrapped in RoutedModel, which records which model served each call
and, if MODEL_FALLBACK is set, sends a call that is still rate limited after LiteLLM's
retries to the fallback model. Both are visible in the run's usage.by_agent.
"""

from __future__ import annotations

import logging
import os
from typing import Any, Literal

from agents import set_tracing_disabled
from agents.extensions.models.litellm_model import LitellmModel
from agents.models.interface import Model

from app.core.config import Settings

logger = logging.getLogger(__name__)

Role = Literal["orchestrator", "specialist", "critic"]
_configured = False


def configure_litellm(settings: Settings) -> None:
    global _configured
    if _configured:
        return
    import litellm

    litellm.suppress_debug_info = True
    if settings.vertex_project:
        os.environ.setdefault("VERTEXAI_PROJECT", settings.vertex_project)
        litellm.vertex_project = settings.vertex_project
    if settings.vertex_location:
        os.environ.setdefault("VERTEXAI_LOCATION", settings.vertex_location)
        litellm.vertex_location = settings.vertex_location
    set_tracing_disabled(True)
    _configured = True


def litellm_model(settings: Settings, name: str) -> LitellmModel:
    """A LiteLLM model for a model string. DeepSeek gets its key from settings (.env or the environment)."""
    configure_litellm(settings)
    api_key = None
    if name.startswith("deepseek/") and settings.deepseek_api_key is not None:
        api_key = settings.deepseek_api_key.get_secret_value()
    return LitellmModel(model=name, api_key=api_key)


def model_for(settings: Settings, role: Role) -> LitellmModel:
    return litellm_model(settings, settings.model_for(role))


def is_rate_limit(exc: BaseException) -> bool:
    """True for a provider rate-limit error (HTTP 429), also when wrapped by the SDK."""
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        if type(current).__name__ == "RateLimitError" or getattr(current, "status_code", None) == 429:
            return True
        seen.add(id(current))
        current = current.__cause__ or current.__context__
    return False


def _name(model: Any) -> str:
    return str(getattr(model, "model", None) or type(model).__name__)


class RoutedModel(Model):
    """Calls the agent's model, falls back on rate limits if configured, and records who served each call."""

    def __init__(self, agent: str, primary: Model, usage: Any, fallback: Model | None = None) -> None:
        self.agent = agent
        self.primary = primary
        self.fallback = fallback if fallback is not None and _name(fallback) != _name(primary) else None
        self.usage = usage
        self.model = _name(primary)

    async def get_response(self, *args: Any, **kwargs: Any):
        try:
            response = await self.primary.get_response(*args, **kwargs)
        except Exception as exc:
            if self.fallback is None or not is_rate_limit(exc):
                raise
            logger.warning("%s: %s is rate limited after retries; using %s", self.agent, self.model, _name(self.fallback))
            response = await self.fallback.get_response(*args, **kwargs)
            self.usage.record(self.agent, _name(self.fallback), fallback=True)
            return response
        self.usage.record(self.agent, self.model)
        return response

    def stream_response(self, *args: Any, **kwargs: Any):  # pragma: no cover - the app does not stream model output
        return self.primary.stream_response(*args, **kwargs)
