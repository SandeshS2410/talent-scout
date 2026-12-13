import argparse, json, sys, uuid
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()
from talent_scout.graph import build, Command  # noqa: E402  (after .env is loaded)

ap = argparse.ArgumentParser(description="Talent Market Scout: hiring request -> market brief")
ap.add_argument("role"); ap.add_argument("location")
ap.add_argument("sample", nargs="?", help="save samples/<sample>.md and .json")
ap.add_argument("--currency", help="e.g. INR, USD; remembered for this --user")
ap.add_argument("--user", default="default", help="name used to remember your currency")
ap.add_argument("--debug", action="store_true", help="show the full error trace")
args = ap.parse_args()
if not args.debug:
    sys.excepthook = lambda t, e, tb: print(f"The run stopped: {t.__name__}: {str(e)[:200]}\n"
                                            "Check your keys, or wait a minute if rate limited. Use --debug for details.")
app = build()
cfg = {"configurable": {"thread_id": str(uuid.uuid4())}, "max_concurrency": 3}
request = {"role": args.role, "location": args.location, **({"currency": args.currency} if args.currency else {})}
state = app.invoke({"request": request, "user_id": args.user.strip().lower()}, cfg)
while "__interrupt__" in state:
    q = state["__interrupt__"][0].value
    if q["type"] == "clarify":
        answer = input("\n".join(q["questions"]) + "\n> ") or "any"
    else:
        print(json.dumps(q["plan"], indent=2))
        raw = input("Press Enter to approve, or type JSON changes: ")
        try:
            answer = json.loads(raw) if raw else "ok"
        except ValueError:
            print("Not valid JSON, try again."); continue
    state = app.invoke(Command(resume=answer), cfg)
print(state["markdown"])
if args.sample:
    out = Path("samples"); out.mkdir(exist_ok=True)
    (out / f"{args.sample}.md").write_text(state["markdown"])
    (out / f"{args.sample}.json").write_text(json.dumps(state["brief"], indent=2))
    print(f"\nSaved samples/{args.sample}.md and samples/{args.sample}.json")
