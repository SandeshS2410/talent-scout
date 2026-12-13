# Talent Market Scout: write-up

**Architecture.** The agent is an explicit LangGraph `StateGraph` over a typed state (request, clarity, Q&A, plan,
postings, batch results, stats, notes, brief). Each node does one job: `intake` loads the remembered currency,
`check` judges clarity with structured output, `ask` and `approve` pause, `plan` drafts title variants, `fetch`
lets the model call the `search_jobs` tool (Adzuna + JSearch) and then de-duplicates, `broaden` widens the search,
`batch` tags relevance and skills, `merge` computes the numbers and `write` produces the Pydantic `Brief`.
The two decisions in the brief live in conditional edges: clarify or skip, and broaden or analyse. Analysis fans
out with `Send` in batches of 20 so it fits the context window at any volume, and parallel outputs merge through list
reducers. I split work so that the model does language (relevance, skills, the summary) and Python does
arithmetic, so each insight carries the IDs of the postings behind it, and `sources` maps IDs to links.

**Human in the loop.** `ask` calls `interrupt()` with 1-3 questions only when the clarity check finds the role or
place ambiguous; the check is a separate node, so resuming with `Command(resume=answer)` re-checks the answer instead
of replaying the question. After two rounds the agent proceeds and records its assumption. `approve` is a second
pause where the user approves or edits the plan; invalid edits are rejected with a note rather than crashing.
A SQLite checkpointer keeps each thread, so the CLI and the Streamlit UI resume the same run. A LangGraph Store
remembers each user's currency across runs.

**Failure modes (honest).** Early runs asked questions about clear requests, miscopied long posting IDs (only
23 of 43 postings were analysed) and silently skipped searches; I fixed these with a tighter prompt, short batch IDs
and code that searches every approved title. An audit then found that the open-jobs figure compared Adzuna's count
with a sample that also held JSearch postings, that some insights had no evidence IDs, and that a lower-case
currency silently dropped all salaries; all three are fixed and tested. What is still weak: few ads disclose pay
(7% in Bangalore, 12% in Austin), so salary bands are often Low confidence; skill
shares rest on JSearch's full descriptions only; title-based relevance can miss synonyms; de-duplication can merge
real openings; and the hiring outlook is a model judgement because there is no candidate-supply data.

**What's next.** Embedding-based relevance and de-duplication, a hand-labelled set to measure skill extraction
accuracy, salary trends over time, candidate-supply data for the outlook, and a hosted database so memory survives
redeploys.
