import re
from collections import Counter
from difflib import SequenceMatcher
from statistics import quantiles

ALIASES = {"ci/cd": "CI/CD", "typescript": "TypeScript", "postgres": "PostgreSQL", "postgresql": "PostgreSQL", "js": "JavaScript", "javascript": "JavaScript",
    "reactjs": "React", "react.js": "React", "k8s": "Kubernetes", "powerbi": "Power BI", "power bi": "Power BI",
    "ms excel": "Excel", "excel": "Excel", "amazon web services": "AWS", "aws": "AWS", "sql": "SQL",
    "nodejs": "Node.js", "node.js": "Node.js", "ml": "Machine learning", "machine learning": "Machine learning"}

def norm(s):
    return re.sub(r"[^a-z0-9+#]+", " ", s.lower()).strip()

def dedupe(jobs):
    """Union-find: merge same id, or same company+city with near-identical titles."""
    parent = list(range(len(jobs)))
    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]; i = parent[i]
        return i
    ids, blocks = {}, {}
    for i, j in enumerate(jobs):
        if j["id"] in ids:
            parent[find(i)] = find(ids[j["id"]])
        ids[j["id"]] = i
        key = (norm(j["company"]), norm(j["location"].split(",")[0]))
        if key[0]:
            for k in blocks.setdefault(key, []):
                if SequenceMatcher(None, norm(j["title"]), norm(jobs[k]["title"])).ratio() > 0.92:
                    parent[find(i)] = find(k)
            blocks[key].append(i)
    best = {}
    for i, j in enumerate(jobs):
        r = find(i)
        score = lambda x: (x["lo"] is not None, len(x["text"]))
        if r not in best or score(j) > score(best[r]):
            best[r] = j
    return list(best.values())

def on_topic(job, titles):
    words = set(norm(job["title"]).split())
    return any(len(words & set(norm(t).split())) >= max(1, len(norm(t).split()) - 1) for t in titles)

def annual(j, currency, rates):
    """Midpoint pay per year in the target currency, or None."""
    mult = {"HOUR": 2080, "DAY": 260, "WEEK": 52, "MONTH": 12, "YEAR": 1}.get((j["period"] or "").upper())
    vals = [v for v in (j["lo"], j["hi"]) if v]
    rate = 1 if j["currency"] == currency else rates.get(j["currency"])
    return sum(vals) / len(vals) * mult * rate if vals and mult and rate else None

def confidence(n, total):
    level = 2 if n >= 30 else 1 if n >= 10 else 0
    if total and n / total < 0.3:
        level -= 1  # evidence covers only a small part of the sample
    return ["Low", "Medium", "High"][max(level, 0)]

def compute(jobs, results, currency, rates):
    tags = {r["id"]: r for r in results}
    used = [j for j in jobs if tags.get(j["id"], {}).get("relevant", True)]
    skills, ids = Counter(), {}
    for j in used:
        for s in {ALIASES.get(x.strip().lower(), x.strip().title()) for x in ([] if j["id"].startswith("az-") else tags.get(j["id"], {}).get("skills", []))} - {"Data Analysis", "Data Analytics", "Analytics", "Data Analyst", "Business Analyst"}:
            skills[s] += 1; ids.setdefault(s, []).append(j["id"])
    pay = sorted((v, j["id"]) for j in used if (v := annual(j, currency, rates)))
    disclosed = len(pay)  # postings with usable pay, counted before outlier trimming
    if len(pay) >= 4:
        q1, _, q3 = quantiles([v for v, _ in pay], n=4, method="inclusive")
        pad = 1.5 * (q3 - q1)
        pay = [p for p in pay if q1 - pad <= p[0] <= q3 + pad]
    salary = None
    if len(pay) >= 3:
        p25, p50, p75 = quantiles([v for v, _ in pay], n=4, method="inclusive")
        salary = {"currency": currency, "period": "year", "p25": round(p25), "median": round(p50), "p75": round(p75)}
    n = len(used)
    analysed = sum(j["id"] in tags for j in used)
    full = sum(j["id"] in tags and not j["id"].startswith("az-") for j in used)
    top = Counter(j["company"] for j in used if j["company"]).most_common(5)
    names = {c for c, _ in top}
    return {"full_descriptions": full, "postings": n, "analysed_by_llm": analysed,
        "posting_ids": [j["id"] for j in used],
        "newest": max((j["created"] for j in used), default="")[:10],
        "oldest": min((j["created"] for j in used if j["created"]), default="")[:10],
        "dated": sum(bool(j["created"]) for j in used),
        "employers": top,
        "employer_ids": [j["id"] for j in used if j["company"] in names],
        "salary": salary, "disclosed": disclosed, "salary_used": len(pay),
        "disclosure_pct": round(100 * disclosed / n) if n else 0,
        "salary_ids": [i for _, i in pay],
        "skills": [{"skill": s, "count": c, "pct": round(100 * c / full), "ids": ids[s]}
                   for s, c in skills.most_common(10)]}

def insights(s, open_count=0, open_query=None):
    """Every finding is built in Python from the postings; evidence_ids list every posting behind it."""
    n = s["postings"]
    def one(text, count, ids, total=n):
        return {"finding": text, "confidence": confidence(count, total), "postings": count, "evidence_ids": list(ids)}
    out = [one(f"{n} relevant postings analysed.", n, s["posting_ids"])]
    if open_count and open_query:
        q = open_query
        out.append({"finding": f"Adzuna reports {open_count:,} ads matching '{q['title']}' in {q['where'] or q['country'].upper()} "
                    f"over the last {q['days']} days (one search, not deduplicated; our postings are a sample).",
                    "confidence": "Medium", "postings": 0, "evidence_ids": []})
    if s["salary"]:
        p = s["salary"]
        trimmed = s["disclosed"] - s["salary_used"]
        out.append(one(f"Median pay {p['currency']} {p['median']:,}/year (middle 50%: {p['p25']:,} to {p['p75']:,}), "
                       f"from {s['salary_used']} postings; {s['disclosure_pct']}% of postings disclose pay"
                       + (f"; {trimmed} outliers removed." if trimmed else "."), s["salary_used"], s["salary_ids"]))
    elif n:
        out.append(one(f"Only {s['disclosed']} of {n} postings disclose usable pay, too few for a salary range.",
                       s["disclosed"], s["salary_ids"]))
    out += [one(f"{k['skill']} appears in {k['count']} of {s['full_descriptions']} full job descriptions ({k['pct']}%).",
                k["count"], k["ids"], s["full_descriptions"]) for k in s["skills"][:5]]
    if s["employers"]:
        names = ", ".join(f"{name} ({c})" for name, c in s["employers"])
        out.append(one(f"Top employers: {names}.", sum(c for _, c in s["employers"]), s["employer_ids"]))
    if s["oldest"]:
        out.append(one(f"Postings are dated {s['oldest']} to {s['newest']}.", s["dated"], s["posting_ids"]))
    return out

def unsupported_numbers(text, facts):
    clean = lambda t: set(re.findall(r"\d+(?:\.\d+)?", t.replace(",", "")))
    return clean(text) - clean(facts)
