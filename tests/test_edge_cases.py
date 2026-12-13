from types import SimpleNamespace
import pytest
from langchain_core.runnables import RunnableLambda
from talent_scout import graph, jobs
from talent_scout.schema import Clarity, Plan

def state(n, attempts=0):
    return {"postings": [{}] * n, "plan": {"target": 100}, "attempts": attempts, "clarity": {"role": "x"}}

def test_over_200_postings_are_batched():
    assert len(graph.route_enough(state(250))) == 13

def test_niche_role_broadens_then_stops():
    assert graph.route_enough(state(3)) == "broaden"
    assert graph.route_enough(state(0, attempts=2)) == "merge"

def test_rate_limit_gives_clear_error(monkeypatch, tmp_path):
    monkeypatch.setattr(jobs, "CACHE", tmp_path)
    monkeypatch.setattr(jobs.time, "sleep", lambda s: None)
    monkeypatch.setattr(jobs.requests, "get", lambda *a, **k: SimpleNamespace(status_code=429))
    with pytest.raises(RuntimeError, match="unavailable"):
        jobs.get_json("https://example.test", {})

def test_both_job_apis_failing_is_reported(monkeypatch):
    def boom(*a):
        raise RuntimeError("down")
    monkeypatch.setattr(jobs, "adzuna", boom)
    monkeypatch.setattr(jobs, "jsearch", boom)
    _, result = jobs.search_jobs.func("Analyst", "Pune", "in")
    assert result["jobs"] == [] and len(result["errors"]) == 2

def test_fallback_model_is_used(monkeypatch):
    def fail(prompt):
        raise ValueError("malformed")
    def fake(fn):
        return SimpleNamespace(with_structured_output=lambda schema: RunnableLambda(fn))
    monkeypatch.setattr(graph, "models", lambda: [fake(fail), fake(lambda p: "backup")])
    assert graph.llm(Plan, "hi") == "backup"

def test_vague_answers_stop_after_two_rounds(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    def fake_llm(schema, prompt):
        if schema is Clarity:
            return Clarity(clear=False, role="Engineer", location="Texas", country="us", questions=["Which?"])
        return Plan(titles=["Engineer"], where="")
    monkeypatch.setattr(graph, "llm", fake_llm)
    app, cfg = graph.build(), {"configurable": {"thread_id": "t"}}
    out = app.invoke({"request": {"role": "Engineer", "location": "Texas"}}, cfg)
    for _ in range(2):
        assert out["__interrupt__"][0].value["type"] == "clarify"
        out = app.invoke(graph.Command(resume="not sure"), cfg)
    assert out["__interrupt__"][0].value["type"] == "approve"
