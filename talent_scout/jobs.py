import hashlib, json, os, random, time
from pathlib import Path
import requests
from langchain_core.tools import tool

CACHE = Path(".cache"); _last = {}
# Local currency per Adzuna country (Adzuna salaries are in the country's currency).
CURRENCY = {"in": "INR", "us": "USD", "gb": "GBP", "ca": "CAD", "au": "AUD", "de": "EUR", "fr": "EUR", "sg": "SGD",
            "at": "EUR", "be": "EUR", "es": "EUR", "it": "EUR", "nl": "EUR", "ch": "CHF", "br": "BRL",
            "mx": "MXN", "nz": "NZD", "pl": "PLN", "za": "ZAR"}
ADZUNA_COUNTRIES = set(CURRENCY)  # countries Adzuna serves; others are skipped without a call

# Live (non-cached) requests made in the current run, per API. Reset by reset_run().
RUN_SPEND = {"adzuna": 0, "jsearch": 0}
# Safe defaults if the .env/secrets do not set a cap. JSearch counts pages (2 per search).
DEFAULT_CAP = {"adzuna": 4, "jsearch": 8}

class QuotaGuard(RuntimeError):
    """Raised instead of making a live call (offline mode or per-run cap)."""

def reset_run():
    RUN_SPEND.update(adzuna=0, jsearch=0)

def offline():
    return os.getenv("JOBS_OFFLINE", "0") == "1"

def _log_usage(api, cost):
    """Append-only monthly count of live requests, kept in .cache/usage.json (never deleted)."""
    f = CACHE / "usage.json"
    try:
        data = json.loads(f.read_text()) if f.exists() else {}
    except ValueError:
        data = {}
    month = time.strftime("%Y-%m")
    data.setdefault(month, {}).setdefault(api, 0)
    data[month][api] += cost
    f.write_text(json.dumps(data, indent=2))

def get_json(url, params, headers=None, gap=2.5, ttl=None, api="other", cost=1):
    """Cached GET with rate limiting, backoff, offline mode and a per-run cap on live calls.
    The cache key (url + params without app_ keys) is unchanged from earlier versions,
    so existing .cache files keep working."""
    CACHE.mkdir(exist_ok=True)
    ttl = ttl if ttl is not None else float(os.getenv("CACHE_TTL_DAYS", "30")) * 86400
    safe = {k: v for k, v in params.items() if not k.startswith("app_")}
    f = CACHE / (hashlib.sha256(json.dumps([url, safe], sort_keys=True).encode()).hexdigest() + ".json")
    if f.exists() and (offline() or time.time() - f.stat().st_mtime < ttl):
        return json.loads(f.read_text())
    if offline():
        raise QuotaGuard("not in cache (offline mode, no call made)")
    cap = int(os.getenv(f"{api.upper()}_MAX_PER_RUN", DEFAULT_CAP.get(api, 1000)))
    for i in range(4):
        if RUN_SPEND.get(api, 0) + cost > cap:
            raise QuotaGuard(f"per-run cap of {cap} live {api} requests reached, no call made")
        time.sleep(max(0, gap - (time.time() - _last.get(url[:30], 0))))
        _last[url[:30]] = time.time()
        RUN_SPEND[api] = RUN_SPEND.get(api, 0) + cost  # count every attempt that may reach the server
        _log_usage(api, cost)
        try:
            r = requests.get(url, params=params, headers=headers, timeout=20)
            if r.status_code == 200:
                data = r.json(); f.write_text(json.dumps(data)); return data
            if r.status_code != 429 and r.status_code < 500:
                raise RuntimeError(f"HTTP {r.status_code} from jobs API")
        except (requests.Timeout, requests.ConnectionError, ValueError):
            pass
        time.sleep(2 ** i + random.random())
    raise RuntimeError("jobs API unavailable after 4 tries")

def adzuna(title, where, country, days, pages):
    if not (os.getenv("ADZUNA_APP_ID") and os.getenv("ADZUNA_APP_KEY")):
        raise QuotaGuard("no Adzuna keys set, skipped")
    if country not in ADZUNA_COUNTRIES:
        raise QuotaGuard(f"Adzuna does not cover country '{country}', skipped")
    out, count = [], 0
    for p in range(1, pages + 1):
        d = get_json(f"https://api.adzuna.com/v1/api/jobs/{country}/search/{p}", {
            "app_id": os.environ["ADZUNA_APP_ID"], "app_key": os.environ["ADZUNA_APP_KEY"],
            "what": title, "where": where, "max_days_old": days, "results_per_page": 50}, api="adzuna")
        count = d.get("count", 0)
        for j in d.get("results", []):
            real = str(j.get("salary_is_predicted", "0")) != "1"
            out.append({"id": f"az-{j['id']}", "title": j.get("title", ""),
                "company": j.get("company", {}).get("display_name", ""),
                "location": j.get("location", {}).get("display_name", ""),
                "text": j.get("description", ""), "created": j.get("created", ""),
                "url": j.get("redirect_url", ""),
                "lo": j.get("salary_min") if real else None,
                "hi": j.get("salary_max") if real else None,
                "period": "YEAR", "currency": CURRENCY.get(country)})
        if len(d.get("results", [])) < 50:
            break
    return out, count

def jsearch(title, where, country, days):
    key = os.getenv("JSEARCH_API_KEY")
    if not key:
        return []
    url = os.getenv("JSEARCH_URL", "https://api.openwebninja.com/jsearch/search-v2")
    head = ({"X-RapidAPI-Key": key, "X-RapidAPI-Host": "jsearch.p.rapidapi.com"}
            if "rapidapi" in url else {"x-api-key": key})
    pages = 2  # JSearch bills one request per page returned; kept at 2 so existing cache entries still match
    d = get_json(url, {"query": f"{title} in {where}" if where else title, "country": country, "num_pages": pages,
                       "date_posted": "month" if days <= 30 else "all"}, head, api="jsearch", cost=pages)
    data = d.get("data", [])
    rows = data.get("jobs", []) if isinstance(data, dict) else data
    return [{"id": f"js-{j.get('job_id')}", "title": j.get("job_title") or "",
        "company": j.get("employer_name") or "", "location": j.get("job_city") or "",
        "text": j.get("job_description") or "", "created": j.get("job_posted_at_datetime_utc") or "",
        "url": j.get("job_apply_link") or "", "lo": j.get("job_min_salary"),
        "hi": j.get("job_max_salary"), "period": j.get("job_salary_period") or "",
        "currency": j.get("job_salary_currency") or CURRENCY.get(country)} for j in rows]

@tool(response_format="content_and_artifact")
def search_jobs(title: str, where: str, country: str, days: int = 30):
    """Search real job postings for one job title. country is a lowercase ISO-2 code."""
    jobs, count, errors = [], 0, []
    try:
        jobs, count = adzuna(title, where, country, days, int(os.getenv("PAGES", "1")))
    except Exception as e:
        errors.append(f"Adzuna '{title}': {str(e)[:90]}" if isinstance(e, QuotaGuard)
                      else f"Adzuna failed for '{title}': {type(e).__name__}: {str(e)[:80]}")
    try:
        jobs += jsearch(title, where, country, days)
    except Exception as e:
        errors.append(f"JSearch '{title}': {str(e)[:90]}" if isinstance(e, QuotaGuard)
                      else f"JSearch failed for '{title}': {type(e).__name__}: {str(e)[:80]}")
    return f"{len(jobs)} postings for {title}", {"jobs": jobs, "count": count, "errors": errors}
