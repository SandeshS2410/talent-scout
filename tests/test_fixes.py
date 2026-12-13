"""Offline tests for the audit fixes. No LLM, no jobs API and no network are used."""
import json, os, time
from types import SimpleNamespace
import pytest
from langchain_core.runnables import RunnableLambda
from talent_scout import graph, jobs, analysis as A
from talent_scout.schema import Batch, Clarity, Plan, Posting, Prose

def posting(i, company="Acme", pay=True, src="az"):
    return {"id": f"{src}-{i}", "title": "Data Analyst", "company": f"{company}{i % 4}-{src}{i}", "location": "Bangalore",
            "text": "SQL and Python", "created": f"2026-11-{10 + i % 15:02d}T00:00:00Z", "url": f"https://x/{i}",
            "lo": 900000 + i * 10000 if pay else None, "hi": 1100000 + i * 10000 if pay else None,
            "period": "YEAR", "currency": "INR"}

def fake_llm(schema, prompt):
    if schema is Clarity:
        return Clarity(clear=True, role="Data Analyst", location="Bangalore", country="IN")
    if schema is Plan:
        return Plan(titles=["Data Analyst", "BI Analyst"], where="Bangalore")
    if schema is Batch:
        rows = json.loads(prompt.rsplit("\n", 1)[1])
        return Batch(items=[Posting(id=r["id"], relevant=True, skills=["sql", "Python"]) for r in rows])
    if schema is Prose:
        return Prose(summary="Demand is steady.", title="Data Analyst", outlook="Competitive", reason="Many employers.")

@pytest.fixture
def offline_graph(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(jobs, "CACHE", tmp_path / ".cache")
    monkeypatch.setattr(graph, "llm", fake_llm)
    monkeypatch.setattr(graph, "models", lambda: [])  # tool calling fails -> planned titles searched directly
    calls = []
    def fake_adzuna(title, where, country, days, pages):
        calls.append(("adzuna", title, where, days))
        return [posting(i) for i in range(40)], 212
    def fake_jsearch(title, where, country, days):
        calls.append(("jsearch", title, where, days))
        return [posting(i, src="js") for i in range(10)]
    monkeypatch.setattr(jobs, "adzuna", fake_adzuna)
    monkeypatch.setattr(jobs, "jsearch", fake_jsearch)
    monkeypatch.setattr(graph.requests, "get", lambda *a, **k: SimpleNamespace(
        json=lambda: {"rates": {"USD": 0.012}, "date": "2026-12-12"}))
    return graph.build(), calls

def run(app, request, user, thread, plan_answer="ok"):
    cfg = {"configurable": {"thread_id": thread}}
    out = app.invoke({"request": request, "user_id": user}, cfg)
    while "__interrupt__" in out:
        out = app.invoke(graph.Command(resume=plan_answer), cfg)
    return out

def test_remembered_currency_is_reused_on_a_new_thread(offline_graph):
    app, _ = offline_graph
    first = run(app, {"role": "Data Analyst", "location": "Bangalore", "currency": "usd"}, "asha", "t1")
    assert first["brief"]["recommendations"]["salary_band"]["currency"] == "USD"
    second = run(app, {"role": "Data Analyst", "location": "Bangalore"}, "asha", "t2")
    assert second["request"]["currency"] == "USD"
    assert "Used remembered currency USD." in second["brief"]["run_notes"]["assumptions"]
    other = run(app, {"role": "Data Analyst", "location": "Bangalore"}, "ravi", "t3")
    assert other["brief"]["recommendations"]["salary_band"]["currency"] == "INR"  # other user: local currency

def test_every_insight_traces_to_listed_postings(offline_graph):
    app, _ = offline_graph
    brief = run(app, {"role": "Data Analyst", "location": "Bangalore"}, "u", "t4")["brief"]
    sources = {s["id"] for s in brief["sources"]}
    assert sources and all(s["url"] for s in brief["sources"])
    for ins in brief["insights"]:
        assert set(ins["evidence_ids"]) <= sources
        if ins["postings"]:  # posting-based findings list every posting behind the count
            assert len(ins["evidence_ids"]) == ins["postings"], ins["finding"]
    assert brief["run_notes"]["search_plan"]["titles"] == ["Data Analyst", "BI Analyst"]
    assert any(q["answer"] == "approved as proposed" for q in brief["run_notes"]["questions_and_answers"])

def test_plan_edit_is_recorded_and_bad_edit_does_not_crash(offline_graph):
    app, calls = offline_graph
    out = run(app, {"role": "Data Analyst", "location": "Bangalore"}, "u", "t5", plan_answer={"titles": ["Data Analyst"]})
    assert {c[1] for c in calls} == {"Data Analyst"}
    assert "edited" in out["brief"]["run_notes"]["questions_and_answers"][-1]["answer"]
    out = run(app, {"role": "Data Analyst", "location": "Bangalore"}, "u", "t6", plan_answer={"titles": []})
    assert any("Plan edit was invalid" in n for n in out["brief"]["run_notes"]["assumptions"])

def test_model_cannot_add_unplanned_searches(monkeypatch):
    seen = []
    monkeypatch.setattr(jobs, "adzuna", lambda t, *a: (seen.append(t), ([], 0))[1])
    monkeypatch.setattr(jobs, "jsearch", lambda *a: [])
    fake = SimpleNamespace(bind_tools=lambda tools: RunnableLambda(lambda p: SimpleNamespace(tool_calls=[
        {"name": "search_jobs", "id": "1", "type": "tool_call", "args": {"title": "Data Analyst"}},
        {"name": "search_jobs", "id": "2", "type": "tool_call", "args": {"title": "Chief Data Officer"}}])))
    monkeypatch.setattr(graph, "models", lambda: [fake])
    out = graph.fetch({"plan": {"titles": ["Data Analyst", "BI Analyst"], "where": "Pune", "country": "in", "days": 30},
                       "postings": [], "open_count": 0})
    assert seen == ["Data Analyst", "BI Analyst"]
    assert any("Chief Data Officer" in n for n in out["notes"])

def test_broadening_limits_titles_and_adds_no_generic_title():
    s = {"plan": {"titles": ["Data Analyst", "BI Analyst", "SQL Analyst"], "where": "Pune", "country": "in", "days": 30},
         "attempts": 0, "clarity": {"role": "Data Analyst"}}
    one = graph.broaden(s)
    assert one["plan"]["titles"] == ["Data Analyst", "BI Analyst"] and one["plan"]["days"] == 90
    two = graph.broaden({**s, "plan": one["plan"], "attempts": 1})
    assert two["plan"]["where"] == "" and two["attempts"] == 2

def test_offline_mode_never_calls_the_network(monkeypatch, tmp_path):
    monkeypatch.setattr(jobs, "CACHE", tmp_path)
    monkeypatch.setenv("JOBS_OFFLINE", "1")
    monkeypatch.setattr(jobs.requests, "get", lambda *a, **k: pytest.fail("network used"))
    with pytest.raises(jobs.QuotaGuard, match="offline"):
        jobs.get_json("https://example.test", {"q": 1})
    monkeypatch.setenv("JOBS_OFFLINE", "0")
    monkeypatch.setattr(jobs.requests, "get", lambda *a, **k: SimpleNamespace(status_code=200, json=lambda: {"ok": 1}))
    jobs.get_json("https://example.test", {"q": 1, "app_key": "secret"})
    old = next(tmp_path.glob("*.json")); os.utime(old, (0, 0))  # make the cached file look years old
    monkeypatch.setenv("JOBS_OFFLINE", "1")
    monkeypatch.setattr(jobs.requests, "get", lambda *a, **k: pytest.fail("network used"))
    assert jobs.get_json("https://example.test", {"q": 1, "app_key": "other"}) == {"ok": 1}

def test_per_run_cap_stops_live_calls(monkeypatch, tmp_path):
    monkeypatch.setattr(jobs, "CACHE", tmp_path)
    monkeypatch.setattr(jobs.time, "sleep", lambda s: None)
    monkeypatch.setenv("ADZUNA_MAX_PER_RUN", "1")
    monkeypatch.setattr(jobs.requests, "get", lambda *a, **k: SimpleNamespace(status_code=200, json=lambda: {}))
    jobs.reset_run()
    jobs.get_json("https://a.test", {"n": 1}, api="adzuna")
    with pytest.raises(jobs.QuotaGuard, match="cap"):
        jobs.get_json("https://a.test", {"n": 2}, api="adzuna")
    assert json.loads((tmp_path / "usage.json").read_text())[time.strftime("%Y-%m")]["adzuna"] == 1

def test_unsupported_country_skips_adzuna_without_a_call(monkeypatch):
    monkeypatch.setenv("ADZUNA_APP_ID", "x"); monkeypatch.setenv("ADZUNA_APP_KEY", "y")
    monkeypatch.setattr(jobs, "get_json", lambda *a, **k: pytest.fail("call made"))
    with pytest.raises(jobs.QuotaGuard, match="does not cover"):
        jobs.adzuna("Data Analyst", "Dubai", "ae", 30, 1)

def test_country_codes_are_normalised():
    assert Clarity(clear=True, role="r", location="l", country=" UK ").country == "gb"

def test_pay_disclosure_counts_postings_before_outlier_trim():
    js = [posting(i) for i in range(10)] + [{**posting(99), "lo": 9e9, "hi": 9e9}]
    st = A.compute(js, [], "INR", {})
    assert st["disclosed"] == 11 and st["salary_used"] == 10 and st["disclosure_pct"] == 100
