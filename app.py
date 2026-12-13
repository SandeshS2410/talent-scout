import json, os, uuid
import streamlit as st
from dotenv import load_dotenv
from talent_scout.graph import build, Command

load_dotenv()
try:
    os.environ.update({k: str(v) for k, v in st.secrets.items()})
except Exception:
    pass
st.set_page_config(page_title="Talent Market Scout")
code = os.getenv("APP_PASSCODE")
if code and st.session_state.get("ok") != code:
    # Protects the free API quota on a public link; reviewers get the passcode with the submission.
    entered = st.text_input("Passcode", type="password")
    if entered != code:
        st.info("Enter the passcode to run searches."); st.stop()
    st.session_state.ok = code
graph = st.cache_resource(build)()
ss = st.session_state
ss.setdefault("uid", str(uuid.uuid4()))

def go(x):
    try:
        with st.spinner("Working on it"):
            ss.result = graph.invoke(x, {"configurable": {"thread_id": ss.tid}, "max_concurrency": 3})
    except Exception as e:
        st.error(f"The run stopped: {type(e).__name__}. Check your API keys, then try again."); st.stop()
    st.rerun()

st.title("Talent Market Scout")
st.caption("Pauses to ask about vague requests and to let you approve the search plan. "
           "Enter the same name next time and your currency is remembered.")
if os.getenv("JOBS_OFFLINE") == "1":
    st.caption("Offline mode: only cached searches are used; no jobs-API calls are made.")
with st.form("request"):
    role = st.text_input("Role", placeholder="Data Analyst")
    loc = st.text_input("Location", placeholder="Bangalore")
    name = st.text_input("Your name (to remember your currency)")
    a, b, c = st.columns(3)
    level = a.selectbox("Seniority", ["", "Junior", "Mid", "Senior"])
    mode = b.selectbox("Work mode", ["", "On-site", "Hybrid", "Remote"])
    cur = c.selectbox("Currency", ["", "INR", "USD", "GBP", "EUR"])
    if st.form_submit_button("Scout the market") and role and loc:
        ss.tid = str(uuid.uuid4())
        go({"request": {"role": role, "location": loc, "seniority": level, "mode": mode, "currency": cur},
            "user_id": name.strip().lower() or ss.uid})

res = ss.get("result")
if res and "__interrupt__" in res:
    q = res["__interrupt__"][0].value
    if q["type"] == "clarify":
        answers = [st.text_input(t, key=f"{ss.tid}{t}") for t in q["questions"]]
        if st.button("Send answers"):
            go(Command(resume="; ".join(x or "any" for x in answers)))
    else:
        text = st.text_area("Search plan (edit if needed)", json.dumps(q["plan"], indent=2), height=240)
        st.caption("Edit titles, where (empty = whole country) or days. Each title costs one API search.")
        if st.button("Approve and search"):
            try:
                go(Command(resume=json.loads(text)))
            except ValueError:
                st.error("The plan is not valid JSON. Fix it and approve again.")
elif res:
    st.markdown(res["markdown"])
    st.download_button("Download JSON", json.dumps(res["brief"], indent=2), "brief.json")
    st.download_button("Download Markdown", res["markdown"], "brief.md")
