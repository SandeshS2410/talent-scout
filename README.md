# Talent Market Scout Agent

A LangGraph agent that turns a hiring request ("Data Analyst, Bangalore") into an evidence-backed market brief:
how many postings were found, what they pay, which skills employers ask for, and how hard the role will be to hire.
It asks the user when the request is vague, lets them approve the search plan, fetches real postings from
Adzuna and JSearch, and writes the brief as JSON and Markdown. Every number in a brief is computed in Python
from the postings, and each insight lists the IDs of the postings behind it (resolvable in `sources`).

## Setup (Python 3.13)
    python3 -m venv .venv && source .venv/bin/activate
    pip install -r requirements.txt
    cp .env.example .env        # then add your keys

Keys: a Gemini key (`GOOGLE_API_KEY`, free tier works), Adzuna `ADZUNA_APP_ID`/`ADZUNA_APP_KEY`, and optionally
`JSEARCH_API_KEY` (RapidAPI) for full job descriptions. Any `provider:model` supported by LangChain's
`init_chat_model` can be used in `LLM_MODEL` and `FALLBACK_MODEL`.

## Run
    python run.py "Data Analyst" "Bangalore" clear              # clear request: no questions
    python run.py "Engineer" "Texas" ambiguous                  # vague request: asks 1-3 questions
    python run.py "Data Analyst" "Pune" --currency USD --user asha   # currency is remembered for "asha"
    streamlit run app.py                                        # web UI with both pauses
    python -m pytest                                            # 20 offline tests, no API calls

At the plan pause, press Enter to approve or type JSON changes, e.g. `{"titles": ["Data Analyst"], "days": 60}`.
The third argument saves `samples/<name>.md` and `samples/<name>.json`.

## Saving API quota
- Every API response is cached in `.cache/`, so repeating a search is free (30 days, `CACHE_TTL_DAYS`).
- `JOBS_OFFLINE=1` uses only cached searches and never calls a jobs API. Used for the samples and the demo.
- `ADZUNA_MAX_PER_RUN` / `JSEARCH_MAX_PER_RUN` cap live requests per run; past the cap a search is skipped and noted.
- The model can only run searches for titles in the approved plan.
- `python cache_report.py` lists cached searches and the live requests counted in `.cache/usage.json`.

## Graph
Generated with `build().get_graph().draw_mermaid()` (dotted arrows are conditional edges; ask and approve pause):

```mermaid
graph TD;
  START([start]) --> intake --> check;
  check -.unclear.-> ask --> check;
  check -.clear.-> plan --> approve --> fetch;
  fetch -.too few.-> broaden --> fetch;
  fetch -.Send per 20.-> batch --> merge;
  fetch -.none found.-> merge;
  merge --> write --> END([end]);
```

    intake -> check --(unclear, < 2 rounds)--> ask (interrupt) -> check
    check --(clear)--> plan -> approve (interrupt) -> fetch
    fetch --(too few, < 2 broadenings)--> broaden -> fetch
    fetch --(enough)--> batch x N (Send, parallel) -> merge -> write -> END

| State field | Meaning |
|---|---|
| `request` | role, location, optional seniority, work mode, currency |
| `user_id` | key for long-term memory (remembered currency) |
| `clarity` | latest clarity check: clear?, role, location, ISO country, questions |
| `qa` | questions asked and answers (clarify rounds and plan approval) |
| `plan` | titles, place, country, days, target |
| `postings` | deduplicated, on-topic postings |
| `open_count`, `open_query` | largest match count Adzuna reported, and for which search |
| `attempts` | broadenings used (max 2) |
| `results` | per-posting relevance and skills from the parallel batches (list reducer) |
| `stats` | numbers computed in Python |
| `notes` | assumptions and failures (list reducer) |
| `brief`, `markdown` | the output |

## Design decisions
- **Numbers in code, words from the model.** The LLM tags relevance and skills and writes the summary; Python
  computes counts, salary quartiles and percentages. The summary is rejected if it contains a number that is not
  in the computed facts (two tries, then a plain fallback).
- **Confidence:** High 30+ postings, Medium 10-29, Low under 10; one level lower if the evidence covers under 30%
  of the sample. Under 10 postings one employer can swing a result; 30 is a common minimum for a stable median.
- **Salary:** only disclosed pay (Adzuna's predicted salaries are excluded), hourly/daily/weekly/monthly annualised,
  converted to one currency (Frankfurter, ECB rates), outliers trimmed with 1.5 x IQR, then median and middle 50%.
- **Skills:** counted once per posting with spelling variants merged, from full descriptions only (JSearch);
  Adzuna returns snippets, which would understate skills.
- **Robustness:** API retries with backoff, cache, per-run caps, fallback LLM, structured output with retries,
  failed batches recorded, and both APIs failing still yields a brief that says so.

## Known limitations
- Skill shares rest on JSearch's full descriptions, a smaller set than all postings.
- Relevance for the "enough postings" check is a title word match; the LLM relevance check comes later.
- De-duplication merges same company + city + near-identical title, so several real openings can count as one.
- The Adzuna "ads reported" figure is one search's count, not deduplicated; it is shown separately from our sample.
- The number check cannot catch a wrong claim made in words. The outlook rating is the model's judgement;
  there is no candidate-supply data.
- Few ads disclose pay, so salary bands are often Low confidence.
- On Streamlit Community Cloud the SQLite files are temporary, so remembered currency can be lost on restart.
  Names typed in the web UI are not authenticated.

## Live demo
https://talent-market-scout-sandesh.streamlit.app (passcode shared with the submission)
