"""Show what is in .cache (read-only) so you can re-run searches for free.

    python cache_report.py

JSearch responses record their query, so they show which titles were searched.
Adzuna responses do not record the query; they are listed by date and size only.
Nothing is changed or deleted.
"""
import json, time
from pathlib import Path

cache = Path(".cache")
if not cache.exists():
    raise SystemExit("No .cache folder here. Run this from the project folder.")
rows = []
for f in sorted(cache.glob("*.json"), key=lambda f: f.stat().st_mtime):
    if f.name == "usage.json":
        continue
    try:
        d = json.loads(f.read_text())
    except ValueError:
        continue
    age = (time.time() - f.stat().st_mtime) / 86400
    params = d.get("parameters") if isinstance(d, dict) else None
    if params:  # JSearch
        data = d.get("data", [])
        n = len(data.get("jobs", []) if isinstance(data, dict) else data)
        rows.append((age, "JSearch", f"{params.get('query')!r} country={params.get('country')} "
                                     f"date_posted={params.get('date_posted')} jobs={n}"))
    elif isinstance(d, dict) and "results" in d:  # Adzuna
        rows.append((age, "Adzuna ", f"count={d.get('count')} results={len(d['results'])} "
                                     f"first title={d['results'][0]['title']!r}" if d["results"] else "no results"))
for age, api, text in rows:
    print(f"{age:5.1f} days old  {api}  {text}")
print(f"\n{len(rows)} cached responses. With JOBS_OFFLINE=1 every one of them is reused, whatever its age.")
usage = cache / "usage.json"
if usage.exists():
    print("Live requests counted by this code (from now on):", usage.read_text())
