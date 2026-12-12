"""Shared run wrapper: times the agent, records tokens/cost/result in SQLite, and optionally posts to GitHub."""
import time
import traceback
from typing import Callable

from .. import db, github


def run_agent(agent: str, number: int | None, fn: Callable[[], dict], post: bool = False) -> dict:
    started = time.time()
    item = None
    try:
        item = github.get_item(number) if number else None
        out = fn()
        meta = out.pop("_meta", {})
        run_id = db.record_run(
            agent=agent, number=number, title=item["title"] if item else out.get("title"),
            kind=item["kind"] if item else None, started_at=started,
            duration_ms=int((time.time() - started) * 1000), status="ok",
            mode=meta.get("mode", "rules"), model=meta.get("model"),
            input_tokens=meta.get("input_tokens", 0), output_tokens=meta.get("output_tokens", 0),
            cost=meta.get("cost", 0.0), result=out,
        )
        if post and number and out.get("github_comment"):
            github.post_comment(number, out["github_comment"])
            if out.get("labels_to_apply"):
                github.add_labels(number, out["labels_to_apply"])
            db.mark_posted(run_id)
        return db.get_run(run_id)
    except Exception as e:  # recorded so failures show up in analytics
        run_id = db.record_run(
            agent=agent, number=number, title=item["title"] if item else None,
            kind=item["kind"] if item else None, started_at=started,
            duration_ms=int((time.time() - started) * 1000), status="error",
            error=f"{type(e).__name__}: {e}", result={"trace": traceback.format_exc()[-2000:]},
        )
        return db.get_run(run_id)


def llm_meta(res) -> dict:
    if res is None:
        return {"mode": "rules"}
    return {"mode": "llm", "model": res.model, "input_tokens": res.input_tokens,
            "output_tokens": res.output_tokens, "cost": round(res.cost, 5)}
