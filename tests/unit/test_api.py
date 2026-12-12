"""REST contract: sources, deterministic analyses for both sources, run history, errors, limits."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import create_app

BANGUMI_PLAN = {
    "mode": "deterministic",
    "plan": {
        "source": "bangumi",
        "operations": ["cohort_compare", "score_popularity_gap"],
        "cohorts": [{"season": {"year": 2025, "season": "spring"}}, {"season": {"year": 2025, "season": "summer"}}],
        "top_n": 5,
    },
}
IMDB_PLAN = {
    "mode": "deterministic",
    "plan": {
        "source": "imdb",
        "operations": ["trend", "rating_distribution", "top_titles"],
        "cohorts": [{"year_from": 1960, "year_to": 2019, "title_types": ["movie"], "min_votes": 100}],
        "trend_by": "decade",
        "rank_by": "votes",
        "top_n": 5,
    },
}


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_sources_describe_capabilities(client):
    sources = {s["source"]: s for s in client.get("/api/v2/sources").json()}
    assert set(sources) == {"bangumi", "imdb"}
    assert sources["bangumi"]["backend"] == "bangumi-api"
    assert sources["imdb"]["backend"] == "duckdb-synthetic-sample"
    assert sources["imdb"]["min_votes_options"] == [0, 100, 1000, 10000, 100000]
    assert {m["role"] for m in sources["imdb"]["metrics"]} == {"score", "votes"}


def test_deterministic_bangumi_run(client):
    response = client.post("/api/v2/analyses", json=BANGUMI_PLAN)
    assert response.status_code == 200, response.text
    run = response.json()
    assert run["status"] == "completed" and run["mode"] == "deterministic"
    assert run["findings"] and not run["flagged_findings"], "template findings must pass the numeric verifier"
    assert all(f["numeric_check"] == "verified" for f in run["findings"])
    assert run["hypotheses"] == [] and run["critic"] is None
    assert {c["kind"] for c in run["charts"]} >= {"bar", "scatter"}
    assert run["usage"]["llm_calls"] == 0

    fetched = client.get(f"/api/v2/analyses/{run['run_id']}").json()
    assert fetched["run_id"] == run["run_id"]
    # Other people's runs are never listed; a run is only reachable by its id.
    assert client.get("/api/v2/analyses").status_code in (404, 405)


def test_deterministic_imdb_run_uses_named_queries(client):
    run = client.post("/api/v2/analyses", json=IMDB_PLAN).json()
    assert run["status"] == "completed", run
    assert all(f["numeric_check"] == "verified" for f in run["findings"])
    query_ids = {d["provenance"]["query_id"] for d in run["datasets"]}
    assert {"imdb.trend", "imdb.rating_value_counts", "imdb.titles"} <= query_ids
    assert all(d["provenance"]["snapshot_date"] == "2026-01-01" for d in run["datasets"])


def test_plan_errors_are_422_with_issues(client):
    bad = {"mode": "deterministic", "plan": {"source": "imdb", "operations": ["trend"], "cohorts": [{"year_from": 2000, "year_to": 2010, "min_votes": 7}]}}
    response = client.post("/api/v2/analyses", json=bad)
    assert response.status_code == 422
    body = response.json()["error"]
    assert body["code"] == "plan_invalid"
    fields = {i["field"] for i in body["issues"]}
    assert "trend_by" in fields and any(f.endswith("min_votes") for f in fields)


def test_request_validation_uses_the_same_error_shape(client):
    response = client.post("/api/v2/analyses", json={"mode": "agent"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "request_invalid"


def test_unknown_run_is_404(client):
    response = client.get("/api/v2/analyses/doesnotexist")
    assert response.status_code == 404 and response.json()["error"]["code"] == "not_found"


def test_upstream_failure_is_503(settings):
    from app.sources.bangumi.client import BangumiClient
    from app.sources.bangumi.source import BangumiSource
    from app.sources.registry import SourceRegistry
    from tests.conftest import bangumi_transport

    broken = BangumiSource(settings, client_factory=lambda: BangumiClient(settings, transport=bangumi_transport({}, fail_with=502)))
    client = TestClient(create_app(settings=settings, registry=SourceRegistry({"bangumi": broken})))
    response = client.post("/api/v2/analyses", json=BANGUMI_PLAN)
    assert response.status_code == 503
    error = response.json()["error"]
    assert error["code"] == "source_unavailable" and error["retryable"] is True


def test_rate_limit_returns_429(settings, registry):
    settings.rate_limit_enabled = True
    settings.rate_limit_deterministic_per_minute = 1
    client = TestClient(create_app(settings=settings, registry=registry))
    assert client.post("/api/v2/analyses", json=IMDB_PLAN).status_code == 200
    limited = client.post("/api/v2/analyses", json=IMDB_PLAN)
    assert limited.status_code == 429 and limited.json()["error"]["code"] == "rate_limited"


def test_openapi_exposes_v2_contract(client):
    spec = client.get("/openapi.json").json()
    assert {"/api/v2/sources", "/api/v2/analyses", "/api/v2/analyses/{run_id}"} <= set(spec["paths"])
    assert "AnalysisRun" in spec["components"]["schemas"]


def test_rate_limit_ignores_client_supplied_forwarded_for(settings, registry):
    settings.rate_limit_enabled = True
    settings.rate_limit_deterministic_per_minute = 1
    client = TestClient(create_app(settings=settings, registry=registry))
    # A spoofed leftmost entry changes on every call; the entry our proxy appended stays the same.
    first = client.post("/api/v2/analyses", json=IMDB_PLAN, headers={"X-Forwarded-For": "1.1.1.1, 9.9.9.9"})
    second = client.post("/api/v2/analyses", json=IMDB_PLAN, headers={"X-Forwarded-For": "2.2.2.2, 9.9.9.9"})
    assert first.status_code == 200 and second.status_code == 429


def _events(response) -> list[dict]:
    import json

    return [json.loads(line) for line in response.text.splitlines() if line]


def test_stream_reports_steps_then_the_run(client):
    response = client.post("/api/v2/analyses/stream", json=IMDB_PLAN)
    assert response.status_code == 200 and response.headers["content-type"].startswith("application/x-ndjson")
    events = _events(response)
    assert events[-1]["type"] == "run" and events[-1]["run"]["status"] == "completed"
    run = events[-1]["run"]
    steps = [e["step"] for e in events if e["type"] == "step"]
    assert steps == run["steps"], "the streamed steps are the steps stored with the run"
    started = [e["name"] for e in events if e["type"] == "started"]
    assert sorted(started) == sorted(s["name"] for s in steps), "every step is announced (steps can nest)"
    assert client.get(f"/api/v2/analyses/{run['run_id']}").status_code == 200


def test_stream_reports_failures_as_a_last_error_event(settings):
    from app.sources.bangumi.client import BangumiClient
    from app.sources.bangumi.source import BangumiSource
    from app.sources.registry import SourceRegistry
    from tests.conftest import bangumi_transport

    broken = BangumiSource(settings, client_factory=lambda: BangumiClient(settings, transport=bangumi_transport({}, fail_with=502)))
    client = TestClient(create_app(settings=settings, registry=SourceRegistry({"bangumi": broken})))
    events = _events(client.post("/api/v2/analyses/stream", json=BANGUMI_PLAN))
    assert events[-1]["type"] == "error"
    assert events[-1]["http_status"] == 503 and events[-1]["error"]["code"] == "source_unavailable"


def test_stream_checks_rate_limits_before_streaming(settings, registry):
    settings.rate_limit_enabled = True
    settings.rate_limit_deterministic_per_minute = 1
    client = TestClient(create_app(settings=settings, registry=registry))
    assert client.post("/api/v2/analyses/stream", json=IMDB_PLAN).status_code == 200
    limited = client.post("/api/v2/analyses/stream", json=IMDB_PLAN)
    assert limited.status_code == 429 and limited.json()["error"]["code"] == "rate_limited"
