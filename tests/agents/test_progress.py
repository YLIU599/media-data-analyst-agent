"""Progress events of an agent run, with scripted models."""

from __future__ import annotations

from app.contracts.report import AnalyzeRequest
from app.service import analyze
from tests.agents.test_pipeline_fake_model import QUESTION, _models


async def test_agent_run_announces_each_agent_and_reports_every_step(registry, settings):
    events = []
    run = await analyze(AnalyzeRequest(mode="agent", question=QUESTION), registry=registry, settings=settings,
                        model_overrides=_models(), on_event=events.append)
    started = [(e.name, e.agent) for e in events if e.type == "started" and e.agent]
    assert started == [
        ("orchestrator", "analysis_orchestrator"),
        ("retrieval specialist", "retrieval_specialist"),
        ("eda specialist", "eda_specialist"),
        ("hypothesis specialist", "hypothesis_specialist"),
        ("critic", "critic"),
    ]
    assert [e.step for e in events if e.type == "step"] == run.steps
