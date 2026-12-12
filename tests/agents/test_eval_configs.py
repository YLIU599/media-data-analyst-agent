"""The evaluation's "multi-agent without critic" configuration, with scripted models."""

from __future__ import annotations

from app.contracts.report import AnalyzeRequest
from app.service import analyze
from tests.agents.test_pipeline_fake_model import QUESTION, _models


async def test_review_false_skips_the_critic_without_a_failure_caveat(registry, settings):
    models = _models()
    run = await analyze(AnalyzeRequest(mode="agent", question=QUESTION), registry=registry, settings=settings,
                        model_overrides=models, review=False)
    assert run.critic is None and models["critic"].calls == 0
    assert "critic" not in {s.name for s in run.steps}
    assert not any("critic check was unavailable" in c for c in run.caveats)
    # Findings rest on the numeric verifier alone: F1 is verified, F2's wrong number is still flagged.
    assert [f.finding_id for f in run.findings] == ["F1"]
    assert [f.finding_id for f in run.flagged_findings] == ["F2"]
