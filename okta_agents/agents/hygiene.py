"""Hygiene agent: a repo-wide sweep (no LLM needed) that flags stale PRs, unlabeled items,
and work that is blocked or on hold for too long."""
from datetime import datetime, timezone

from .. import github

STALE_DAYS = 30
AGING_DAYS = 14


def _age_days(ts: str) -> float:
    return (datetime.now(timezone.utc) - datetime.fromisoformat(ts.replace("Z", "+00:00"))).total_seconds() / 86400


def run() -> dict:
    items = github.list_items("open", per_page=100)
    flags = []
    for i in items:
        idle = _age_days(i["updated_at"])
        age = _age_days(i["created_at"])
        reasons = []
        if idle >= STALE_DAYS:
            reasons.append(f"no activity for {int(idle)} days")
        elif i["kind"] == "pr" and age >= AGING_DAYS and not i["draft"]:
            reasons.append(f"open {int(age)} days without merge")
        if i["kind"] == "issue" and not i["labels"]:
            reasons.append("issue has no labels")
        if any(l in ("blocked", "On Hold") for l in i["labels"]) and idle >= AGING_DAYS:
            reasons.append(f"'{[l for l in i['labels'] if l in ('blocked', 'On Hold')][0]}' for {int(idle)}+ days")
        if reasons:
            flags.append({"number": i["number"], "kind": i["kind"], "title": i["title"], "user": i["user"],
                          "url": i["url"], "age_days": round(age, 1), "idle_days": round(idle, 1), "reasons": reasons})
    flags.sort(key=lambda f: -f["idle_days"])
    return {
        "title": f"Hygiene sweep of {len(items)} open items",
        "open_total": len(items),
        "open_prs": sum(1 for i in items if i["kind"] == "pr"),
        "open_issues": sum(1 for i in items if i["kind"] == "issue"),
        "flagged": flags,
        "_meta": {"mode": "rules"},
    }
