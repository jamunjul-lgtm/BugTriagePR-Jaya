"""Aggregations for the analytics dashboard, computed from the runs/feedback tables."""
import statistics
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone

from . import db

AGENTS = ["triage", "review", "hygiene"]


def _pct(values: list[int], q: float) -> int:
    if not values:
        return 0
    s = sorted(values)
    return s[min(len(s) - 1, int(round(q * (len(s) - 1))))]


def summary(days: int = 30) -> dict:
    since = time.time() - days * 86400
    runs = db.all_runs_since(since)
    ok = [r for r in runs if r["status"] == "ok"]
    judged = [r for r in runs if r.get("verdict")]

    day_keys = [datetime.fromtimestamp(since + 86400 * (i + 1), timezone.utc).strftime("%Y-%m-%d") for i in range(days)]
    per_day = {d: {a: 0 for a in AGENTS} for d in day_keys}
    cost_day = {d: 0.0 for d in day_keys}
    for r in runs:
        d = datetime.fromtimestamp(r["started_at"], timezone.utc).strftime("%Y-%m-%d")
        if d in per_day and r["agent"] in AGENTS:
            per_day[d][r["agent"]] += 1
            cost_day[d] += r["cost"] or 0

    latency = defaultdict(list)
    for r in ok:
        latency[r["agent"]].append(r["duration_ms"] or 0)

    triage = [r["result"] for r in ok if r["agent"] == "triage" and isinstance(r["result"], dict)]
    reviews = [r["result"] for r in ok if r["agent"] == "review" and isinstance(r["result"], dict)]
    sev = Counter()
    rules = Counter()
    for rv in reviews:
        for f in rv.get("findings", []):
            sev[f["severity"]] += 1
            rules[f["rule"]] += 1

    by_agent = {}
    for a in AGENTS:
        ar = [r for r in runs if r["agent"] == a]
        aj = [r for r in ar if r.get("verdict")]
        by_agent[a] = {
            "runs": len(ar),
            "errors": sum(1 for r in ar if r["status"] == "error"),
            "p50_ms": _pct(latency[a], 0.5), "p90_ms": _pct(latency[a], 0.9),
            "cost": round(sum(r["cost"] or 0 for r in ar), 4),
            "tokens": sum((r["input_tokens"] or 0) + (r["output_tokens"] or 0) for r in ar),
            "acceptance": round(sum(1 for r in aj if r["verdict"] == "accept") / len(aj), 3) if aj else None,
            "posted": sum(1 for r in ar if r["posted"]),
        }

    return {
        "days": days,
        "kpis": {
            "runs": len(runs),
            "success_rate": round(len(ok) / len(runs), 3) if runs else None,
            "acceptance_rate": round(sum(1 for r in judged if r["verdict"] == "accept") / len(judged), 3) if judged else None,
            "judged": len(judged),
            "cost": round(sum(r["cost"] or 0 for r in runs), 4),
            "llm_share": round(sum(1 for r in runs if r["mode"] == "llm") / len(runs), 3) if runs else None,
            "items_covered": len({r["number"] for r in ok if r["number"]}),
            "avg_review_score": round(statistics.mean(rv["score"] for rv in reviews), 1) if reviews else None,
        },
        "runs_per_day": [{"date": d, **per_day[d]} for d in day_keys],
        "cost_per_day": [{"date": d, "cost": round(cost_day[d], 4)} for d in day_keys],
        "by_agent": by_agent,
        "triage_categories": Counter(t["category"] for t in triage).most_common(),
        "triage_priorities": sorted(Counter(t["priority"] for t in triage).items()),
        "triage_areas": Counter(t["area"] for t in triage).most_common(),
        "review_severity": [[s, sev.get(s, 0)] for s in ["blocker", "major", "minor", "nit"]],
        "review_rules": rules.most_common(),
        "review_verdicts": Counter(rv["verdict"] for rv in reviews).most_common(),
    }


def repo_health(items: list[dict]) -> dict:
    now = datetime.now(timezone.utc)
    buckets = [("<1d", 1), ("1–7d", 7), ("7–30d", 30), ("30–90d", 90), ("90d+", 10**6)]
    counts = {b: 0 for b, _ in buckets}
    authors = Counter()
    for i in items:
        if i["kind"] != "pr":
            continue
        age = (now - datetime.fromisoformat(i["created_at"].replace("Z", "+00:00"))).total_seconds() / 86400
        authors[i["user"]] += 1
        for name, lim in buckets:
            if age < lim:
                counts[name] += 1
                break
    return {
        "open_prs": sum(1 for i in items if i["kind"] == "pr"),
        "open_issues": sum(1 for i in items if i["kind"] == "issue"),
        "drafts": sum(1 for i in items if i.get("draft")),
        "pr_age": [[k, v] for k, v in counts.items()],
        "top_authors": authors.most_common(8),
    }
