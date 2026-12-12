"""Triage agent: classifies an issue or PR, rates priority, maps it to a docs area, finds likely
duplicates, suggests labels, and drafts a first response."""
import re

from .. import config, github, llm
from .base import llm_meta

CATEGORIES = ["content-error", "broken-link", "missing-docs", "code-sample-bug", "api-reference",
              "site-bug", "feature-request", "question", "docs-update", "release-notes", "dependencies", "other"]
AREAS = ["guides", "concepts", "api-reference", "release-notes", "code-samples", "site-infra", "other"]
PRIORITIES = ["P0", "P1", "P2", "P3"]

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["category", "area", "priority", "confidence", "summary", "rationale",
                 "suggested_labels", "duplicate_of", "needs_info", "draft_reply"],
    "properties": {
        "category": {"type": "string", "enum": CATEGORIES},
        "area": {"type": "string", "enum": AREAS},
        "priority": {"type": "string", "enum": PRIORITIES},
        "confidence": {"type": "number"},
        "summary": {"type": "string"},
        "rationale": {"type": "string"},
        "suggested_labels": {"type": "array", "items": {"type": "string"}},
        "duplicate_of": {"type": "array", "items": {"type": "integer"}},
        "needs_info": {"type": "array", "items": {"type": "string"}},
        "draft_reply": {"type": "string"},
    },
}

SYSTEM = f"""You triage issues and pull requests for {config.REPO}, the source of developer.okta.com
(a VuePress site; content lives under {config.DOCS_ROOT}docs/: guides/, concepts/, reference/, release-notes/).

Priority guide:
- P0: docs actively mislead users into a security problem, or the site/build is broken.
- P1: incorrect steps, API reference errors, or broken code samples on a high-traffic page.
- P2: missing or unclear content, broken links, outdated screenshots.
- P3: typos, style, nice-to-haves.

Only suggest labels from the repository's existing label set. duplicate_of may only contain numbers from
the candidate list you are given, and only when they describe the same problem. The draft_reply is posted
publicly by a maintainer after review: be concise, thank the reporter, and ask for anything in needs_info.
confidence is 0-1."""


def _area_from_paths(paths: list[str]) -> str:
    joined = " ".join(paths)
    for key, area in [("release-notes", "release-notes"), ("/reference/", "api-reference"), ("/guides/", "guides"),
                      ("/concepts/", "concepts"), ("/code/", "code-samples")]:
        if key in joined:
            return area
    if any(p.endswith((".js", ".vue", ".scss", ".json", ".yml")) for p in paths):
        return "site-infra"
    return "other"


def _rules(item: dict, paths: list[str], candidates: list[dict], repo_labels: list[str]) -> dict:
    text = f"{item['title']} {item['body']}".lower()
    title = item["title"].lower()
    if item["kind"] == "pr":
        if "release" in title and re.search(r"\d{4}\.\d+", title):
            cat = "release-notes"
        elif item["user"].startswith("dependabot") or "bump " in title:
            cat = "dependencies"
        else:
            cat = "docs-update"
    elif "broken link" in text or "404" in text:
        cat = "broken-link"
    elif re.search(r"\b(incorrect|wrong|error|mistake|outdated|typo)\b", text):
        cat = "content-error"
    elif "?" in item["title"] or text.startswith(("how ", "can ", "is ")):
        cat = "question"
    else:
        cat = "other"
    area = _area_from_paths(paths) if paths else (
        "api-reference" if re.search(r"/api/v1|endpoint|api reference", text) else "guides")
    prio = "P1" if cat in ("content-error", "code-sample-bug") and area == "api-reference" else \
           "P2" if cat in ("content-error", "broken-link", "missing-docs") else "P3"
    if re.search(r"security|vulnerab|leak|secret", text):
        prio = "P1"
    labels = [l for l in repo_labels if l.lower() in ("docs release",) and cat == "release-notes"]
    if cat == "dependencies" and "dependencies" in repo_labels:
        labels.append("dependencies")
    if item.get("draft") and "Work In Progress" in repo_labels:
        labels.append("Work In Progress")
    words = set(re.findall(r"[a-z]{5,}", title))
    dups = [c["number"] for c in candidates
            if c["number"] != item["number"] and len(words & set(re.findall(r"[a-z]{5,}", c["title"].lower()))) >= 3]
    return {
        "category": cat, "area": area, "priority": prio, "confidence": 0.45,
        "summary": item["title"], "rationale": "Rule-based classification (no Claude credentials configured).",
        "suggested_labels": labels, "duplicate_of": dups, "needs_info": [],
        "draft_reply": f"Thanks for the report, @{item['user']}! We've triaged this as {cat} ({prio}) in {area}.",
    }


def run(number: int) -> dict:
    item = github.get_item(number)
    paths = [f["filename"] for f in github.pr_files(number)] if item["kind"] == "pr" else []
    repo_labels = github.labels()
    keywords = " ".join(re.findall(r"[A-Za-z]{5,}", item["title"])[:4])
    try:
        candidates = [c for c in github.search_issues(keywords, limit=6) if c["number"] != number] if keywords else []
    except github.GitHubError:
        candidates = []

    prompt = (
        f"Repository labels: {repo_labels}\n\n"
        f"Item #{item['number']} ({item['kind']}) by @{item['user']}, opened {item['created_at']}\n"
        f"Current labels: {item['labels']}\nTitle: {item['title']}\n\nBody:\n{item['body'] or '(empty)'}\n\n"
        + (f"Changed files:\n" + "\n".join(paths[:60]) + "\n\n" if paths else "")
        + "Possible duplicates:\n"
        + ("\n".join(f"#{c['number']} [{c['state']}] {c['title']}" for c in candidates) or "(none found)")
    )
    res = llm.structured(SYSTEM, prompt, SCHEMA, max_tokens=8000)
    out = res.data if res else _rules(item, paths, candidates, repo_labels)
    out["suggested_labels"] = [l for l in out["suggested_labels"] if l in repo_labels]
    out["duplicate_of"] = [d for d in out["duplicate_of"] if d in {c["number"] for c in candidates}]
    out["candidates"] = candidates
    out["labels_to_apply"] = [l for l in out["suggested_labels"] if l not in item["labels"]]
    out["github_comment"] = (
        f"**Triage bot** — `{out['category']}` · `{out['area']}` · **{out['priority']}**\n\n{out['draft_reply']}"
        + (f"\n\nPossible duplicate of " + ", ".join(f"#{d}" for d in out["duplicate_of"]) if out["duplicate_of"] else "")
    )
    out["_meta"] = llm_meta(res)
    return out
