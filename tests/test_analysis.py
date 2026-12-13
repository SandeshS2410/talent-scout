from talent_scout import analysis as A

def job(i, **kw):
    return {"id": str(i), "title": "Data Analyst", "company": f"C{i}", "location": "Pune", "text": "",
            "created": "2026-12-01", "lo": 100, "hi": 100, "period": "YEAR", "currency": "INR", **kw}

def test_dedupe():
    assert len(A.dedupe([job(1, company="X"), job(2, company="X")])) == 1

def test_hourly_and_missing_pay():
    assert A.annual(job(1, period="HOUR", lo=10, hi=10), "INR", {}) == 20800
    assert A.annual(job(1, lo=None, hi=None), "INR", {}) is None

def test_large_sample_counts_skill_once():
    jobs = [job(i) for i in range(250)]
    res = [{"id": str(i), "relevant": True, "skills": ["Postgres", "PostgreSQL"]} for i in range(250)]
    assert A.compute(jobs, res, "INR", {})["skills"][0]["count"] == 250

def test_empty():
    assert A.compute([], [], "INR", {})["salary"] is None
