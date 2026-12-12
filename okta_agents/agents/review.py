"""Review agent: reviews a docs PR's diff for technical accuracy, clarity, Okta style, broken links,
and unsafe sample code. Rule-based checks always run; Claude adds the judgment-based findings."""
from .. import github, llm, style_rules
from .base import llm_meta

SEVERITIES = ["blocker", "major", "minor", "nit"]
SEV_WEIGHT = {"blocker": 25, "major": 10, "minor": 4, "nit": 1}
MAX_PATCH_CHARS = 400_000

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["summary", "verdict", "findings", "strengths"],
    "properties": {
        "summary": {"type": "string"},
        "verdict": {"type": "string", "enum": ["approve", "comment", "request_changes"]},
        "strengths": {"type": "array", "items": {"type": "string"}},
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["file", "line", "severity", "rule", "message", "suggestion"],
                "properties": {
                    "file": {"type": "string"},
                    "line": {"type": "integer"},
                    "severity": {"type": "string", "enum": SEVERITIES},
                    "rule": {"type": "string", "enum": ["accuracy", "security", "clarity", "style",
                                                        "links", "structure", "code-sample", "consistency"]},
                    "message": {"type": "string"},
                    "suggestion": {"type": "string"},
                },
            },
        },
    },
}

SYSTEM = """You are a senior technical writer and Okta identity engineer reviewing a pull request to the
Okta developer documentation (developer.okta.com, VuePress markdown).

Review only the added or changed lines. Prioritise, in order:
1. accuracy / security: wrong OAuth 2.0 / OIDC / Okta API behaviour, insecure guidance (implicit flow
   recommended for new apps, secrets in front-end code, disabled PKCE, over-broad scopes), wrong endpoints.
2. code-sample: samples that will not run, mismatched variable names, real-looking credentials.
3. clarity and structure: steps out of order, missing prerequisites, ambiguous UI paths.
4. style: Okta docs voice (second person, present tense, "sign in" not "login" as a verb, sentence-case
   headings, {yourOktaDomain} placeholders).

Report line numbers in the NEW file, taken from the diff hunk headers. Do not repeat issues that are already
in the "automated checks" list you are given. Prefer a few high-value findings over many nits; it is fine to
return no findings. verdict is request_changes only for blocker or major accuracy/security problems."""


def _score(findings: list[dict]) -> int:
    return max(0, 100 - sum(SEV_WEIGHT.get(f["severity"], 1) for f in findings))


def run(number: int) -> dict:
    item = github.get_item(number)
    if item["kind"] != "pr":
        raise ValueError(f"#{number} is an issue, not a pull request.")
    files = github.pr_files(number)
    rule_findings = style_rules.check_files(files)

    docs_files = [f for f in files if f["filename"].endswith((".md", ".yaml", ".yml", ".js", ".vue"))]
    diff = ""
    for f in docs_files:
        chunk = f"\n### {f['filename']} ({f['status']}, +{f['additions']}/-{f['deletions']})\n{f['patch']}\n"
        if len(diff) + len(chunk) > MAX_PATCH_CHARS:
            diff += f"\n### {f['filename']} — omitted, diff budget reached\n"
            continue
        diff += chunk

    prompt = (
        f"PR #{number}: {item['title']} by @{item['user']}\n\nDescription:\n{item['body'] or '(empty)'}\n\n"
        f"Automated checks already found:\n"
        + ("\n".join(f"- {f['file']}:{f['line']} {f['message']}" for f in rule_findings) or "(none)")
        + f"\n\nDiff:\n{diff}"
    )
    res = llm.structured(SYSTEM, prompt, SCHEMA) if diff.strip() else None

    llm_findings = [f | {"source": "llm"} for f in (res.data["findings"] if res else [])]
    findings = sorted(llm_findings + rule_findings, key=lambda f: SEVERITIES.index(f["severity"]))
    if res:
        verdict, summary, strengths = res.data["verdict"], res.data["summary"], res.data["strengths"]
    else:
        blocking = any(f["severity"] in ("blocker", "major") for f in findings)
        verdict = "request_changes" if blocking else ("comment" if findings else "approve")
        summary = f"Rule-based review of {len(files)} file(s); {len(findings)} finding(s)."
        strengths = []

    counts = {s: sum(1 for f in findings if f["severity"] == s) for s in SEVERITIES}
    lines = [f"**Docs review bot** — verdict: `{verdict}` · quality score {_score(findings)}/100", "", summary, ""]
    for f in findings[:25]:
        lines.append(f"- **{f['severity']}** `{f['file'].replace('packages/@okta/vuepress-site/', '')}:{f['line']}` "
                     f"— {f['message']} _Suggestion:_ {f['suggestion']}")
    return {
        "title": item["title"],
        "summary": summary, "verdict": verdict, "strengths": strengths,
        "score": _score(findings), "severity_counts": counts, "findings": findings,
        "files_reviewed": [f["filename"] for f in docs_files], "files_total": len(files),
        "github_comment": "\n".join(lines),
        "_meta": llm_meta(res),
    }
