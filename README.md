# Okta Docs Agents

AI agents for [okta/okta-developer-docs](https://github.com/okta/okta-developer-docs), with a web dashboard and analytics.

| Agent | What it does | Needs Claude? |
|---|---|---|
| **Triage** | Classifies an issue or PR (category, docs area, P0–P3), finds likely duplicates, suggests labels from the repo's own label set, drafts a first reply. | Optional (rule-based fallback) |
| **Review** | Reviews a PR diff for technical accuracy, insecure OAuth/OIDC guidance, broken code samples, clarity, and Okta style. Deterministic checks (placeholders, secrets, inclusive language, link format, frontmatter) always run and are merged in. Gives a verdict and a 0–100 quality score. | Optional (rules still run) |
| **Hygiene** | Repo-wide sweep: stale PRs/issues, unlabeled issues, items stuck in `blocked` / `On Hold`. | No |

The dashboard has three views:
- **Inbox**: live open issues/PRs with one-click Triage/Review, batch triage, and a hygiene sweep.
- **Runs**: every agent run, with a detail drawer showing findings, the comment the agent would post, and 👍/👎 feedback.
- **Analytics**: runs per day by agent, success and human-acceptance rates, Claude spend, p50/p90 latency, triage category/priority mix, review findings by severity and rule, and open-PR age.

## Run it

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env        # then fill in ANTHROPIC_API_KEY and GITHUB_TOKEN
.venv/bin/python -m okta_agents.cli serve
```

Open http://127.0.0.1:8000.

CLI (for scripts and CI):

```bash
python -m okta_agents.cli triage 6524
python -m okta_agents.cli review 6524
python -m okta_agents.cli hygiene
```

## Read-only by default

Okta owns this repo, so the agents **never write to GitHub** unless `GITHUB_WRITE=true` and `GITHUB_TOKEN` has write access. In read-only mode you still get every analysis, plus the exact comment the agent would post (with a copy button) so a maintainer can paste it.

To run the agents automatically, use `.github/workflows/okta-docs-agents.yml` in a repo where you have write access (a fork, or upstream if the maintainers adopt it). Add `ANTHROPIC_API_KEY` as a repository secret.

## How it works

- `okta_agents/llm.py`: calls Claude (`claude-opus-5-5`, adaptive thinking, JSON-schema structured output, server-side refusal fallback). If no credentials are set it returns `None` and the agents use their rule paths.
- `okta_agents/agents/`: `triage.py`, `review.py`, `hygiene.py`; `base.py` times each run and records tokens, cost, and result.
- `okta_agents/style_rules.py`: deterministic docs lint over the added lines of a diff.
- `okta_agents/db.py` / `analytics.py`: SQLite run and feedback store, plus the dashboard aggregations.
- `okta_agents/server.py` + `static/`: FastAPI JSON API and a no-build vanilla JS UI with hand-drawn SVG charts (light and dark mode).

## Adding an agent

1. Create `okta_agents/agents/<name>.py` with a `run(...)` that returns a dict (put `_meta` from `llm_meta(res)` in it).
2. Add a route in `server.py` that calls `run_agent("<name>", number, ...)`.
3. Add `<name>` to `AGENTS` in `analytics.py` and `app.js` so it shows up in the charts.

Ideas: a release-notes drafter for `Release 20xx.yy` PRs, a broken-link crawler for the live site, or an API-reference drift checker against the Okta OpenAPI spec.
