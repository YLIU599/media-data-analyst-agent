"""PROTECTED TEST: the agent workflow with scripted (mock) models.

The models are fakes; the tools, executor, verifier, critic wiring and status rules are
real, and data comes from the recorded Bangumi fixture. This checks orchestration and the
code-side guarantees, not model quality (see evals/ for that). Do not weaken.
"""

from __future__ import annotations

import pytest

from app.contracts.report import AnalyzeRequest
from app.service import analyze
from tests.agents.fake_model import Fail, Final, ScriptedModel, ToolCall, last_tool_output

QUESTION = "Compare 2025 spring and 2025 summer anime on Bangumi."
COHORTS = [{"season": {"year": 2025, "season": "spring"}}, {"season": {"year": 2025, "season": "summer"}}]


def _eda_findings(items):
    evidence = last_tool_output(items)["evidence"]
    mean = {e["cohort"]: e for e in evidence if e["metric"] == "mean_score"}
    spring, summer = mean["2025-spring"], mean["2025-summer"]
    return Final(
        {
            "findings": [
                {
                    "statement": f"2025-spring averaged {spring['value']:.2f} versus {summer['value']:.2f} for 2025-summer.",
                    "evidence_ids": [spring["id"], summer["id"]],
                },
                {"statement": "2025-summer has a mean score of 9.99.", "evidence_ids": [summer["id"]]},
            ],
            "notes": [],
        }
    )


HYPOTHESES = Final(
    {
        "hypotheses": [
            {
                "statement": "Summer titles may include more sequels of established franchises.",
                "rationale": "F1 shows a slightly higher summer mean.",
                "supporting_finding_ids": ["F1"],
                "test_suggestion": "Tag sequels and compare mean scores with and without them.",
                "confidence": "low",
            }
        ]
    }
)

CRITIC_SAYS_ALL_SUPPORTED = Final(
    {
        "verdict": "pass",
        "summary": "Claims match the evidence.",
        "finding_reviews": [
            {"finding_id": "F1", "support": "supported", "reason": "Matches E-items."},
            {"finding_id": "F2", "support": "supported", "reason": "Looks fine."},
        ],
        "hypothesis_reviews": [{"hypothesis_id": "H1", "label": "plausible_untested", "reason": "Testable."}],
    }
)


def _summary(answer="Summer anime scored slightly higher than spring on Bangumi.", status="answered"):
    return Final(
        {
            "status": status,
            "answer": answer,
            "selected_finding_ids": ["F1", "F2"],
            "selected_hypothesis_ids": ["H1"],
            "caveats": [],
            "follow_up_questions": ["Which 2025 summer titles are rated far above their audience size?"],
        }
    )


def _models(*, orchestrator_turns=None, critic_turn=CRITIC_SAYS_ALL_SUPPORTED, hypothesis_turns=None):
    orchestrator_turns = orchestrator_turns or [
        ToolCall("run_retrieval_specialist", {"request": "2025 spring and summer anime", "source": "bangumi"}),
        ToolCall("run_eda_specialist", {"focus": "compare mean scores"}),
        ToolCall("run_hypothesis_specialist", {"focus": "explain the difference"}),
        _summary(),
    ]
    return {
        "analysis_orchestrator": ScriptedModel("orchestrator", orchestrator_turns),
        "retrieval_specialist": ScriptedModel("retrieval", [
            ToolCall("resolve_cohorts", {"source": "bangumi", "cohorts": COHORTS}),
            Final({"cohort_labels": ["2025-spring", "2025-summer"], "coverage_notes": []}),
        ]),
        "eda_specialist": ScriptedModel("eda", [
            ToolCall("compare_cohorts", {"cohort_labels": ["2025-spring", "2025-summer"]}),
            _eda_findings,
        ]),
        "hypothesis_specialist": ScriptedModel("hypothesis", hypothesis_turns or [HYPOTHESES]),
        "critic": ScriptedModel("critic", [critic_turn]),
    }


async def _run(registry, settings, models, question=QUESTION):
    return await analyze(AnalyzeRequest(mode="agent", question=question), registry=registry, settings=settings, model_overrides=models)


async def test_orchestrator_delegates_and_code_checks_every_claim(registry, settings):
    models = _models()
    run = await _run(registry, settings, models)

    assert run.status == "completed" and run.source == "bangumi"
    assert [(s.name, s.agent) for s in run.steps if s.agent] == [
        ("retrieval specialist", "retrieval_specialist"),
        ("eda specialist", "eda_specialist"),
        ("hypothesis specialist", "hypothesis_specialist"),
        ("orchestrator", "analysis_orchestrator"),
        ("critic", "critic"),
    ]
    assert all(m.turns == [] for m in models.values()), "every scripted turn was used"
    assert run.usage.llm_calls == 10

    assert [f.finding_id for f in run.findings] == ["F1"]
    assert run.findings[0].numeric_check == "verified" and run.findings[0].status == "evidence_backed"
    # The critic called F2 supported, but its number is not in the evidence: code flags it anyway.
    assert [f.finding_id for f in run.flagged_findings] == ["F2"]
    assert run.flagged_findings[0].numeric_check == "mismatch"
    assert "9.99" in (run.flagged_findings[0].numeric_detail or "")

    assert run.hypotheses[0].status == "exploratory"
    assert run.critic is not None and run.critic.verdict == "pass"
    assert {e.evidence_id for e in run.evidence} >= set(run.findings[0].evidence_ids)
    assert run.datasets and run.datasets[0].provenance.backend == "bangumi-api"
    assert run.charts, "compare_cohorts registers charts"


async def test_critic_failure_is_never_a_pass(registry, settings):
    run = await _run(registry, settings, _models(critic_turn=Fail(RuntimeError("model unavailable"))))
    assert run.critic is None
    assert any("critic check was unavailable" in c for c in run.caveats)
    assert [f.finding_id for f in run.findings] == ["F1"]
    assert [f.finding_id for f in run.flagged_findings] == ["F2"]


async def test_critic_can_flag_a_numerically_correct_finding(registry, settings):
    critic = Final(
        {
            "verdict": "revise",
            "summary": "F1 overstates.",
            "finding_reviews": [
                {"finding_id": "F1", "support": "unsupported", "reason": "Claims a cause."},
                {"finding_id": "F2", "support": "unsupported", "reason": "Number not in evidence."},
            ],
            "hypothesis_reviews": [{"hypothesis_id": "H1", "label": "overreach", "reason": "Stated as fact."}],
        }
    )
    run = await _run(registry, settings, _models(critic_turn=critic))
    assert run.findings == []
    assert {f.finding_id for f in run.flagged_findings} == {"F1", "F2"}
    assert run.hypotheses[0].status == "flagged"


async def test_code_runs_hypothesis_step_if_orchestrator_skips_it(registry, settings):
    turns = [
        ToolCall("run_retrieval_specialist", {"request": "2025 spring and summer anime", "source": "bangumi"}),
        ToolCall("run_eda_specialist", {"focus": "compare mean scores"}),
        _summary(),
    ]
    run = await _run(registry, settings, _models(orchestrator_turns=turns))
    assert any(s.name == "hypothesis specialist (run by code)" for s in run.steps)
    assert [h.hypothesis_id for h in run.hypotheses] == ["H1"]


async def test_wrong_number_in_answer_is_replaced(registry, settings):
    turns = [
        ToolCall("run_retrieval_specialist", {"request": "2025 spring and summer anime", "source": "bangumi"}),
        ToolCall("run_eda_specialist", {"focus": "compare mean scores"}),
        ToolCall("run_hypothesis_specialist", {"focus": "explain"}),
        _summary(answer="Summer averaged 7.77, well above spring."),
    ]
    run = await _run(registry, settings, _models(orchestrator_turns=turns))
    assert "7.77" not in run.answer
    assert run.answer == run.findings[0].statement
    assert any("replaced by the verified findings" in c for c in run.caveats)


async def test_out_of_scope_question_uses_no_tools(registry, settings, bangumi_calls):
    models = {
        "analysis_orchestrator": ScriptedModel("orchestrator", [
            Final({"status": "out_of_scope", "answer": "I analyse rating data for anime, movies and TV.",
                   "selected_finding_ids": [], "selected_hypothesis_ids": [], "caveats": [], "follow_up_questions": []})
        ]),
        "critic": ScriptedModel("critic", []),
    }
    run = await _run(registry, settings, models, question="What's the weather in Paris?")
    assert run.status == "out_of_scope"
    assert run.evidence == [] and run.critic is None
    assert bangumi_calls == []


async def test_model_outage_is_a_typed_error(registry, settings):
    from app.core.errors import LlmUnavailable

    models = {"analysis_orchestrator": ScriptedModel("orchestrator", [Fail(ConnectionError("vertex down"))])}
    with pytest.raises(LlmUnavailable):
        await _run(registry, settings, models)


async def test_critic_timeout_returns_run_without_critic(registry, settings):

    settings.agent_timeout_seconds = 60
    settings.critic_reserve_seconds = 20
    run = await _run(registry, settings, _models(critic_turn=Fail(TimeoutError())))
    assert run.status == "completed" and run.critic is None
    assert any("critic check was unavailable" in c for c in run.caveats)
