"""Command line entry point, used locally and from GitHub Actions.

  python -m okta_agents.cli triage 6524
  python -m okta_agents.cli review 6524 --post
  python -m okta_agents.cli hygiene
  python -m okta_agents.cli serve --port 8000
"""
import argparse
import json

from . import db


def main() -> None:
    p = argparse.ArgumentParser(prog="okta-agents")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("triage", "review"):
        s = sub.add_parser(name)
        s.add_argument("number", type=int)
        s.add_argument("--post", action="store_true", help="post the result to GitHub (needs GITHUB_WRITE=true)")
    sub.add_parser("hygiene")
    s = sub.add_parser("serve")
    s.add_argument("--port", type=int, default=8000)
    args = p.parse_args()

    if args.cmd == "serve":
        import uvicorn
        uvicorn.run("okta_agents.server:app", host="127.0.0.1", port=args.port)
        return

    from .agents import hygiene, review, triage
    from .agents.base import run_agent
    db.init()
    if args.cmd == "hygiene":
        r = run_agent("hygiene", None, hygiene.run)
    else:
        mod = triage if args.cmd == "triage" else review
        r = run_agent(args.cmd, args.number, lambda: mod.run(args.number), args.post)
    print(json.dumps(r, indent=2, default=str))
    if r["status"] != "ok":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
