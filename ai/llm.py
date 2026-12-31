"""The language model behind every agent: chat(system, user, schema, examples, max_tokens, history) -> text.
examples are (input, output) pairs of worked examples. Without an API key there is no model, and every agent
falls back to plain scripted lines."""
from __future__ import annotations

import os
import re
import threading

MODEL = "claude-haiku-5-5"
PRICE = (0.10, 0.50)        # dollars per million input and output tokens
PLAIN = ("Write the way a good human writer does: no semicolons, no dashes, and none of the stock phrases "
         "(a testament to, palpable, delve, a tapestry of, a symphony of, could not help but, little did).")


class LLMError(RuntimeError):
    pass


def plain(text: str) -> str:
    """Semicolons become full stops and dashes commas, whatever the model writes."""
    text = re.sub(r"\s*[\u2014\u2013]\s*", ", ", text)
    text = re.sub(r"(?<=\w) - (?=\w)", ", ", text)
    text = re.sub(r";\s+([a-z])", lambda m: ". " + m.group(1).upper(), text)
    return text.replace(";", ".")


def _key() -> str:
    """ANTHROPIC_API_KEY from the environment, else from the .env file next to main.py (kept out of git)."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        return os.environ["ANTHROPIC_API_KEY"]
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
    try:
        with open(path, encoding="utf-8") as f:
            pairs = dict(line.strip().split("=", 1) for line in f if "=" in line and not line.startswith("#"))
    except OSError:
        return ""
    return pairs.get("ANTHROPIC_API_KEY", "").strip().strip('"')


class Anthropic:
    """Worked examples go into the system prompt as <example> blocks, and the system prompt is cached, so the
    examples cost a tenth after the first call. JSON replies use structured outputs, so they always parse."""

    def __init__(self, key: str, timeout: float = 60):
        import anthropic
        self.sdk = anthropic
        self.client = anthropic.Anthropic(api_key=key, timeout=timeout, max_retries=2)
        self.model, self.name = MODEL, f"anthropic:{MODEL}"
        self.usage = {"calls": 0, "input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
        self._lock = threading.Lock()

    def chat(self, system: str, user: str, schema: dict | None = None, examples=None, max_tokens: int = 300,
             history=None) -> str:
        """history: earlier (user, assistant) turns of this same conversation, e.g. one suspect's memory."""
        shown = "".join(f"<example>\n<input>\n{q}\n</input>\n<output>\n{a}\n</output>\n</example>\n"
                        for q, a in examples or ())
        prompt = system + "\n\n" + PLAIN + (f"\n\n<examples>\n{shown}</examples>" if shown else "")
        config = {"effort": "low"}
        if schema:
            config["format"] = {"type": "json_schema", "schema": {**schema, "additionalProperties": False}}
        try:
            reply = self.client.messages.create(
                model=self.model, max_tokens=max_tokens + 2048,      # room for thinking before the answer
                system=[{"type": "text", "text": prompt, "cache_control": {"type": "ephemeral"}}],
                messages=[m for q, a in history or () for m in ({"role": "user", "content": q},
                                                                 {"role": "assistant", "content": a})]
                + [{"role": "user", "content": user}], output_config=config)
        except self.sdk.APIError as problem:
            raise LLMError(f"{self.model}: {problem}") from problem
        u = reply.usage
        with self._lock:
            self.usage["calls"] += 1
            self.usage["input"] += u.input_tokens
            self.usage["output"] += u.output_tokens
            self.usage["cache_read"] += u.cache_read_input_tokens or 0
            self.usage["cache_write"] += u.cache_creation_input_tokens or 0
        if reply.stop_reason in ("refusal", "max_tokens"):
            raise LLMError(f"{self.model}: stopped with {reply.stop_reason}")
        return plain("".join(b.text for b in reply.content if b.type == "text"))

    def cost(self) -> float:
        """Dollars spent so far in this run."""
        inp, out = PRICE
        u = self.usage
        return (u["input"] * inp + u["cache_read"] * inp * 0.1 + u["cache_write"] * inp * 1.25 + u["output"] * out) / 1e6


def connect():
    """Claude Haiku if there is an API key, else None."""
    key = _key()
    return Anthropic(key) if key else None
