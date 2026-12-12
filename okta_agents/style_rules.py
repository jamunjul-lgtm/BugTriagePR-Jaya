"""Deterministic docs checks run on the added lines of a PR diff. These run with or without Claude
and are merged into the review agent's findings."""
import re

# (pattern, message, suggestion, severity). Kept close to the Okta developer docs conventions
# and to the repo's own .woke.yaml inclusive-language checks.
# An Okta org URL such as https://dev-123456.okta.com, but not Okta's own public sites.
ORG_URL = r"https?://(?!(?:developer|www|help|support|login)\.okta\.com)[a-z0-9-]+\.(?:okta|oktapreview)\.com\b"
# Rules that also apply inside code fences: samples are where secrets and real org URLs leak.
CODE_RULES = {"blocker", ORG_URL}

LINE_RULES = [
    (r"\bclick here\b", "Avoid \"click here\" link text; describe the destination.", "Use descriptive link text.", "minor"),
    (r"\b(whitelist|blacklist)\b", "Non-inclusive term (the repo's woke check also flags this).", "Use allowlist / blocklist.", "major"),
    (r"\b(master|slave)\b(?!\s*branch)", "Non-inclusive term.", "Use primary / replica (or main).", "major"),
    (r"\b(simply|just|easily|obviously)\b", "Minimizing language can frustrate readers.", "Remove the word.", "nit"),
    (r"\be\.g\.|\bi\.e\.", "Latin abbreviations are discouraged in Okta docs.", "Use \"for example\" / \"that is\".", "nit"),
    (r"\blog ?in to\b|\blogin to\b", "Okta docs use \"sign in\" for the verb.", "Use \"sign in to\".", "minor"),
    (r"\bOKTA\b(?![-_])", "Product name casing.", "Use \"Okta\".", "nit"),
    (ORG_URL, "Real-looking Okta org URL in docs.", "Use the {yourOktaDomain} placeholder.", "minor"),
    (r"https?://developer\.okta\.com/docs/", "Absolute link to the docs site.", "Use a relative /docs/... link so it works in previews.", "nit"),
    (r"\bTODO\b|\bTBD\b|\bFIXME\b", "Unresolved placeholder text.", "Resolve before merging.", "major"),
    (r"(?:api[_-]?key|client[_-]?secret|token)\s*[:=]\s*['\"]?[A-Za-z0-9_\-]{24,}", "Possible secret in sample code.", "Replace with a placeholder like {clientSecret}.", "blocker"),
    (r"\s+$", "Trailing whitespace.", "Trim the line.", "nit"),
]


def check_patch(filename: str, patch: str) -> list[dict]:
    findings: list[dict] = []
    if not patch:
        return findings
    is_md = filename.endswith(".md")
    new_line = 0
    in_code = False
    added_frontmatter = False
    for raw in patch.splitlines():
        if raw.startswith("@@"):
            m = re.search(r"\+(\d+)", raw)
            new_line = int(m.group(1)) - 1 if m else 0
            continue
        if raw.startswith("-"):
            continue
        new_line += 1
        if not raw.startswith("+"):
            if raw.strip().startswith("```"):
                in_code = not in_code
            continue
        line = raw[1:]
        if line.strip().startswith("```"):
            in_code = not in_code
            continue
        if new_line == 1 and line.strip() == "---":
            added_frontmatter = True
        if not is_md:
            continue
        for pattern, msg, fix, sev in LINE_RULES:
            # Prose rules don't apply inside code fences; the secret and org-URL rules do.
            if in_code and sev not in CODE_RULES and pattern not in CODE_RULES:
                continue
            if re.search(pattern, line, flags=0 if pattern == r"\bOKTA\b(?![-_])" else re.IGNORECASE):
                findings.append({"file": filename, "line": new_line, "severity": sev, "rule": "style",
                                 "message": msg, "suggestion": fix, "source": "rules"})
        if re.search(r"\]\((?!https?:|#|/|mailto:|\{)[^)]+\)", line):
            findings.append({"file": filename, "line": new_line, "severity": "minor", "rule": "links",
                             "message": "Relative link without a leading slash may break in VuePress.",
                             "suggestion": "Use a root-relative /docs/... path.", "source": "rules"})
        if re.match(r"#\s", line) and not added_frontmatter:
            findings.append({"file": filename, "line": new_line, "severity": "nit", "rule": "structure",
                             "message": "H1 in body; VuePress pages usually take the title from frontmatter.",
                             "suggestion": "Set `title:` in frontmatter and start the body at ##.", "source": "rules"})
    return findings


def check_files(files: list[dict]) -> list[dict]:
    out: list[dict] = []
    for f in files:
        out.extend(check_patch(f["filename"], f.get("patch", "")))
        if f["filename"].endswith(".md") and f["status"] == "added" and f.get("patch"):
            if "\n+title:" not in f["patch"]:
                out.append({"file": f["filename"], "line": 1, "severity": "major", "rule": "frontmatter",
                            "message": "New page has no `title:` in its frontmatter.",
                            "suggestion": "Add a frontmatter block with title and meta description.", "source": "rules"})
    return out
