"""Minimal client for any OpenAI-compatible chat endpoint. Standard library only."""
from __future__ import annotations

import http.client
import json
import os
import re
import ssl
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path


class LLMError(RuntimeError):
    pass


@dataclass
class Reply:
    message: dict
    usage: dict = field(default_factory=dict)


def load_dotenv(path: str | Path = ".env") -> None:
    path = Path(path)
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and not key.startswith("#") and value:
            os.environ.setdefault(key.strip(), value.strip().strip("'\""))


class ChatModel:
    def __init__(self, name: str, config: dict):
        self.name = name
        self.config = config
        self.key = os.environ.get(config["key_env"], "")
        if not self.key:
            raise LLMError(f"Set {config['key_env']} in .env to use {name}")

    def complete(self, messages: list[dict], tools: list[dict]) -> Reply:
        body = {"model": self.config["model"], "messages": messages, "tools": tools,
                **self.config.get("extra_body", {})}
        request = urllib.request.Request(
            self.config["base_url"].rstrip("/") + "/chat/completions",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.key}"})
        for attempt in range(5):
            try:
                with urllib.request.urlopen(request, timeout=600) as response:
                    data = json.load(response)
                # The message is stored and sent back exactly as received: some providers
                # reject the next turn if their reasoning fields are dropped.
                return Reply(data["choices"][0]["message"], data.get("usage") or {})
            except urllib.error.HTTPError as ex:
                detail = self._redact(ex.read().decode(errors="replace"))[:500]
                if ex.code not in (408, 429, 500, 502, 503, 504, 529):
                    raise LLMError(f"{self.name}: HTTP {ex.code}: {detail}") from ex
                error = f"HTTP {ex.code}: {detail}"
            except (OSError, ssl.SSLError, http.client.HTTPException, KeyError,
                    IndexError, TypeError, ValueError) as ex:
                error = self._redact(repr(ex))
            if attempt < 4:
                time.sleep(2 ** attempt * 2)
        raise LLMError(f"{self.name}: gave up after 5 attempts: {error}")

    def _redact(self, text: str) -> str:
        # Providers like to answer "your api key ****1234 is invalid".
        return re.sub(r"\*{2,}[\w-]*", "[redacted]", text.replace(self.key, "[redacted]"))

    def cost(self, usage: dict) -> float | None:
        return cost_usd(self.config, usage)


def normalize_usage(usage: dict) -> dict:
    details = usage.get("prompt_tokens_details") or {}
    return {
        "input": usage.get("prompt_tokens", 0) or 0,
        "cached": usage.get("prompt_cache_hit_tokens", details.get("cached_tokens", 0)) or 0,
        "output": usage.get("completion_tokens", 0) or 0,
    }


def cost_usd(config: dict, usage: dict) -> float | None:
    prices = [config.get(f"usd_per_m_{k}") for k in ("input", "cached_input", "output")]
    if any(p is None for p in prices):
        return None
    fresh = usage["input"] - usage["cached"]
    return (fresh * prices[0] + usage["cached"] * prices[1] + usage["output"] * prices[2]) / 1e6


def load_model(name: str, path: str | Path = "models.json") -> ChatModel:
    config = json.loads(Path(path).read_text())
    if name not in config or name.startswith("_"):
        raise LLMError(f"{name!r} is not in {path}")
    return ChatModel(name, config[name])
