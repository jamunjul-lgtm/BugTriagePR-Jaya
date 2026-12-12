"""Claude calls with JSON-schema structured output. Returns None when no credentials are configured,
so every agent can fall back to its rule-based path."""
import json
import os
from dataclasses import dataclass

from . import config


@dataclass
class LLMResult:
    data: dict
    input_tokens: int
    output_tokens: int
    model: str

    @property
    def cost(self) -> float:
        return self.input_tokens / 1e6 * config.PRICE_IN + self.output_tokens / 1e6 * config.PRICE_OUT


class LLMRefused(RuntimeError):
    pass


_client = None


def available() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


def _get_client():
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic()
    return _client


def structured(system: str, prompt: str, schema: dict, max_tokens: int = 16000) -> LLMResult | None:
    if not available():
        return None
    client = _get_client()
    # Stream so long PR diffs never hit an HTTP timeout; server-side fallback reroutes a
    # safety-classifier decline to another model inside the same call.
    with client.beta.messages.stream(
        model=config.MODEL,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": prompt}],
        thinking={"type": "adaptive"},
        output_config={"effort": config.EFFORT, "format": {"type": "json_schema", "schema": schema}},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    ) as stream:
        msg = stream.get_final_message()
    if msg.stop_reason == "refusal":
        raise LLMRefused("Claude declined this request.")
    if msg.stop_reason == "max_tokens":
        raise RuntimeError("Response hit max_tokens before the JSON was complete.")
    text = "".join(b.text for b in msg.content if b.type == "text")
    return LLMResult(json.loads(text), msg.usage.input_tokens, msg.usage.output_tokens, msg.model)
