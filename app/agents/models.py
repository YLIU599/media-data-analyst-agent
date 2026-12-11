"""LiteLLM model routing: one model string per agent role, configured by environment.

The default routes every role to Gemini 3.5 Flash on Vertex AI (global endpoint). The
critic can be pointed at a different model (MODEL_CRITIC) so that review is not done by
the model that wrote the draft; any LiteLLM provider string works.
"""

from __future__ import annotations

import os
from typing import Literal

from agents import set_tracing_disabled
from agents.extensions.models.litellm_model import LitellmModel

from app.core.config import Settings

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


def model_for(settings: Settings, role: Role) -> LitellmModel:
    configure_litellm(settings)
    return LitellmModel(model=settings.model_for(role))
