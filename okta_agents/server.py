"""FastAPI app: JSON API for the agents plus the static dashboard."""
import threading
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import analytics, config, db, github, llm
from .agents import hygiene, review, triage
from .agents.base import run_agent

STATIC = Path(__file__).parent / "static"
app = FastAPI(title="Okta Docs Agents")
db.init()

_batch = {"running": False, "done": 0, "total": 0}


@app.exception_handler(github.GitHubError)
def _gh_error(_, exc):
    from fastapi.responses import JSONResponse
    return JSONResponse({"detail": str(exc)}, status_code=502)


@app.get("/api/status")
def status():
    try:
        rl = github.rate_limit()
    except Exception:
        rl = {}
    return {"repo": config.REPO, "model": config.MODEL, "llm": llm.available(),
            "github_token": bool(config.GITHUB_TOKEN), "github_write": config.GITHUB_WRITE and bool(config.GITHUB_TOKEN),
            "rate_limit": rl, "batch": _batch}


@app.get("/api/items")
def items(state: str = "open"):
    data = github.list_items(state, per_page=50)
    last = {}
    for r in db.list_runs(limit=500):
        if r["number"] and r["status"] == "ok":
            last.setdefault((r["number"], r["agent"]), r)
    for i in data:
        t, rv = last.get((i["number"], "triage")), last.get((i["number"], "review"))
        i["triage"] = {"run_id": t["id"], "priority": t["result"]["priority"], "category": t["result"]["category"]} if t else None
        i["review"] = {"run_id": rv["id"], "score": rv["result"]["score"], "verdict": rv["result"]["verdict"]} if rv else None
    return data


class RunReq(BaseModel):
    post: bool = False


@app.post("/api/run/{agent}/{number}")
def run(agent: str, number: int, req: RunReq | None = None):
    post = bool(req and req.post)
    if post and not (config.GITHUB_WRITE and config.GITHUB_TOKEN):
        raise HTTPException(400, "Posting to GitHub is disabled (set GITHUB_WRITE=true and GITHUB_TOKEN).")
    if agent == "triage":
        return run_agent("triage", number, lambda: triage.run(number), post)
    if agent == "review":
        return run_agent("review", number, lambda: review.run(number), post)
    raise HTTPException(404, f"Unknown agent {agent}")


@app.post("/api/run/hygiene")
def run_hygiene():
    return run_agent("hygiene", None, hygiene.run)


@app.post("/api/batch/triage")
def batch_triage(limit: int = 10):
    if _batch["running"]:
        raise HTTPException(409, "A batch is already running.")
    triaged = {r["number"] for r in db.list_runs(limit=1000, agent="triage") if r["status"] == "ok"}
    todo = [i["number"] for i in github.list_items("open", per_page=50) if i["number"] not in triaged][:limit]

    def work():
        _batch.update(running=True, done=0, total=len(todo))
        try:
            for n in todo:
                run_agent("triage", n, lambda n=n: triage.run(n))
                _batch["done"] += 1
        finally:
            _batch["running"] = False

    threading.Thread(target=work, daemon=True).start()
    return {"queued": todo}


@app.get("/api/runs")
def runs(agent: str | None = None, limit: int = 100):
    return db.list_runs(limit, agent)


@app.get("/api/runs/{run_id}")
def run_detail(run_id: int):
    r = db.get_run(run_id)
    if not r:
        raise HTTPException(404)
    return r


class FeedbackReq(BaseModel):
    verdict: str
    note: str = ""


@app.post("/api/runs/{run_id}/feedback")
def feedback(run_id: int, req: FeedbackReq):
    if req.verdict not in ("accept", "reject"):
        raise HTTPException(400, "verdict must be accept or reject")
    db.add_feedback(run_id, req.verdict, req.note)
    return db.get_run(run_id)


@app.post("/api/runs/{run_id}/post")
def post_run(run_id: int):
    r = db.get_run(run_id)
    if not r or not r["number"] or not isinstance(r["result"], dict):
        raise HTTPException(404)
    github.post_comment(r["number"], r["result"]["github_comment"])
    if r["result"].get("labels_to_apply"):
        github.add_labels(r["number"], r["result"]["labels_to_apply"])
    db.mark_posted(run_id)
    return db.get_run(run_id)


@app.get("/api/analytics")
def get_analytics(days: int = 30):
    out = analytics.summary(days)
    try:
        out["repo"] = analytics.repo_health(github.list_items("open", per_page=100))
    except github.GitHubError as e:
        out["repo"] = {"error": str(e)}
    return out


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
