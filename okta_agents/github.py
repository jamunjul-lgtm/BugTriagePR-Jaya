"""Thin GitHub REST client with an in-memory TTL cache (unauthenticated calls are limited to 60/hour)."""
import time
from typing import Any

import httpx

from . import config

_cache: dict[str, tuple[float, Any]] = {}


class GitHubError(RuntimeError):
    pass


def _client() -> httpx.Client:
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if config.GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {config.GITHUB_TOKEN}"
    return httpx.Client(base_url="https://api.github.com", headers=headers, timeout=30)


def _get(path: str, params: dict | None = None, accept: str | None = None) -> Any:
    key = f"{path}?{sorted((params or {}).items())}|{accept}"
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < config.GITHUB_CACHE_TTL:
        return hit[1]
    with _client() as c:
        r = c.get(path, params=params, headers={"Accept": accept} if accept else None)
    if r.status_code == 403 and r.headers.get("x-ratelimit-remaining") == "0":
        raise GitHubError("GitHub rate limit reached. Set GITHUB_TOKEN to raise it to 5,000 requests/hour.")
    if r.status_code >= 400:
        raise GitHubError(f"GitHub {r.status_code} for {path}: {r.text[:200]}")
    data = r.text if accept and "diff" in accept else r.json()
    _cache[key] = (time.time(), data)
    return data


def rate_limit() -> dict:
    with _client() as c:
        return c.get("/rate_limit").json().get("rate", {})


def repo_info() -> dict:
    return _get(f"/repos/{config.REPO}")


def labels() -> list[str]:
    return [l["name"] for l in _get(f"/repos/{config.REPO}/labels", {"per_page": 100})]


def list_items(state: str = "open", per_page: int = 50) -> list[dict]:
    """Issues and PRs together (the issues endpoint returns both)."""
    items = _get(f"/repos/{config.REPO}/issues", {"state": state, "per_page": per_page, "sort": "updated"})
    return [_slim(i) for i in items]


def get_item(number: int) -> dict:
    return _slim(_get(f"/repos/{config.REPO}/issues/{number}"))


def search_issues(query: str, limit: int = 5) -> list[dict]:
    q = f"repo:{config.REPO} {query}"
    res = _get("/search/issues", {"q": q, "per_page": limit})
    return [_slim(i) for i in res.get("items", [])]


def pr_files(number: int) -> list[dict]:
    files = _get(f"/repos/{config.REPO}/pulls/{number}/files", {"per_page": 100})
    return [
        {"filename": f["filename"], "status": f["status"], "additions": f["additions"],
         "deletions": f["deletions"], "patch": f.get("patch", "")}
        for f in files
    ]


def pr_detail(number: int) -> dict:
    return _get(f"/repos/{config.REPO}/pulls/{number}")


def _slim(i: dict) -> dict:
    return {
        "number": i["number"],
        "title": i["title"],
        "body": (i.get("body") or "")[:8000],
        "kind": "pr" if "pull_request" in i else "issue",
        "state": i["state"],
        "user": i["user"]["login"],
        "labels": [l["name"] for l in i.get("labels", [])],
        "comments": i.get("comments", 0),
        "created_at": i["created_at"],
        "updated_at": i["updated_at"],
        "closed_at": i.get("closed_at"),
        "draft": i.get("draft", False),
        "url": i["html_url"],
    }


# --- write actions (only used when GITHUB_WRITE=true) ---------------------------------

def post_comment(number: int, body: str) -> None:
    _write("POST", f"/repos/{config.REPO}/issues/{number}/comments", {"body": body})


def add_labels(number: int, names: list[str]) -> None:
    if names:
        _write("POST", f"/repos/{config.REPO}/issues/{number}/labels", {"labels": names})


def _write(method: str, path: str, payload: dict) -> None:
    if not (config.GITHUB_WRITE and config.GITHUB_TOKEN):
        raise GitHubError("Write actions are disabled. Set GITHUB_WRITE=true and a GITHUB_TOKEN with write access.")
    with _client() as c:
        r = c.request(method, path, json=payload)
    if r.status_code >= 400:
        raise GitHubError(f"GitHub {r.status_code}: {r.text[:200]}")
