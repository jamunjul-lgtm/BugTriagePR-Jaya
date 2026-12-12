"""Runtime configuration, read from environment variables (or a local .env file)."""
import os
from pathlib import Path


def _load_dotenv() -> None:
    env = Path(__file__).resolve().parent.parent / ".env"
    if not env.exists():
        return
    for line in env.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()

REPO = os.environ.get("TARGET_REPO", "okta/okta-developer-docs")
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
# Agents never write to GitHub unless this is explicitly turned on AND the token can write.
GITHUB_WRITE = os.environ.get("GITHUB_WRITE", "false").lower() == "true"

MODEL = os.environ.get("CLAUDE_MODEL", "claude-opus-5-5")
EFFORT = os.environ.get("CLAUDE_EFFORT", "medium")
# Per-million-token prices used for the cost analytics (Claude Opus 5.5 list price).
PRICE_IN = float(os.environ.get("PRICE_INPUT_PER_MTOK", "4.0"))
PRICE_OUT = float(os.environ.get("PRICE_OUTPUT_PER_MTOK", "20.0"))

DB_PATH = os.environ.get("AGENTS_DB", str(Path(__file__).resolve().parent.parent / "agents.db"))
GITHUB_CACHE_TTL = int(os.environ.get("GITHUB_CACHE_TTL", "300"))

# Docs content lives here in the monorepo.
DOCS_ROOT = "packages/@okta/vuepress-site/"
