"""Which model served each agent, and the rate-limit fallback, with scripted models."""

from __future__ import annotations

import pytest

from app.agents.models import RoutedModel, is_rate_limit
from app.analysis.state import UsageCounter
from tests.agents.fake_model import Fail, Final, ScriptedModel, ToolCall
from tests.agents.test_pipeline_fake_model import _models, _run, _summary


class RateLimitError(Exception):
    status_code = 429


async def test_usage_records_the_model_behind_each_agent(registry, settings):
    run = await _run(registry, settings, _models())
    served = {(u.agent, u.model, u.fallback): u.calls for u in run.usage.by_agent}
    assert served == {
        ("analysis_orchestrator", "fake/orchestrator", False): 4,
        ("retrieval_specialist", "fake/retrieval", False): 2,
        ("eda_specialist", "fake/eda", False): 2,
        ("hypothesis_specialist", "fake/hypothesis", False): 1,
        ("critic", "fake/critic", False): 1,
    }
    assert sum(served.values()) == run.usage.llm_calls
    assert run.critic is not None and run.critic.model == "fake/critic"
    assert run.usage.models == sorted({model for _, model, _ in served})


async def test_rate_limited_call_goes_to_the_fallback_and_is_recorded(registry, settings):
    models = _models(orchestrator_turns=[
        Fail(RateLimitError("429 quota")),
        ToolCall("run_eda_specialist", {"focus": "compare mean scores"}),
        ToolCall("run_hypothesis_specialist", {"focus": "explain the difference"}),
        _summary(),
    ])
    fallback = ScriptedModel("fallback", [
        ToolCall("run_retrieval_specialist", {"request": "2025 spring and summer anime", "source": "bangumi"}),
    ])
    run = await _run(registry, settings, models | {"fallback": fallback})

    assert run.status == "completed"
    assert fallback.turns == [] and all(m.turns == [] for m in models.values())
    served = {(u.agent, u.model, u.fallback): u.calls for u in run.usage.by_agent}
    assert served[("analysis_orchestrator", "fake/fallback", True)] == 1
    assert served[("analysis_orchestrator", "fake/orchestrator", False)] == 3


async def test_other_errors_do_not_fall_back(registry, settings):
    from app.core.errors import LlmUnavailable

    fallback = ScriptedModel("fallback", [Final({})])
    models = {"analysis_orchestrator": ScriptedModel("orchestrator", [Fail(ConnectionError("vertex down"))]), "fallback": fallback}
    with pytest.raises(LlmUnavailable):
        await _run(registry, settings, models)
    assert fallback.calls == 0


def test_rate_limit_detection_follows_the_cause_chain():
    try:
        try:
            raise RateLimitError("429")
        except RateLimitError as inner:
            raise RuntimeError("wrapped") from inner
    except RuntimeError as outer:
        assert is_rate_limit(outer)
    assert not is_rate_limit(TimeoutError())


def test_same_model_is_not_its_own_fallback():
    primary = ScriptedModel("x", [])
    assert RoutedModel("critic", primary, UsageCounter(), fallback=ScriptedModel("x", [])).fallback is None
