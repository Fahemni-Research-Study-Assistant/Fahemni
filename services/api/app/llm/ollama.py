"""Minimal Ollama client that asks for a JSON reply matching a schema.

Default model is qwen2.5:3b, the development baseline benchmarked in
ai-models/inference/benchmark_result.md. Override with OLLAMA_MODEL.
"""

import json
import math
import os

import httpx


class LLMError(RuntimeError):
    """The model replied, but the reply could not be used."""


class LLMUnavailableError(LLMError):
    """Ollama could not be reached, or the model is not downloaded."""


class LLMConfigError(ValueError):
    """An Ollama setting (environment variable) is invalid."""


def _positive_number(name: str, value, kind):
    try:
        number = kind(value)
    except (TypeError, ValueError):
        raise LLMConfigError(f"{name}={value!r} is not a valid number.") from None
    if number <= 0:
        raise LLMConfigError(f"{name}={value!r} must be greater than 0.")
    return number


def _temperature(value) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise LLMConfigError(f"OLLAMA_TEMPERATURE={value!r} is not a valid number.") from None
    if not math.isfinite(number) or not 0 <= number <= 2:
        raise LLMConfigError("OLLAMA_TEMPERATURE must be between 0 and 2.")
    return number


class OllamaClient:
    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        timeout: float | None = None,
        num_ctx: int | None = None,
        temperature: float | None = None,
        client: httpx.Client | None = None,
    ):
        self.base_url = (base_url or os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")).rstrip("/")
        self.model_name = model or os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
        self.timeout = _positive_number(
            "OLLAMA_TIMEOUT", timeout or os.getenv("OLLAMA_TIMEOUT", "600"), float
        )
        # Tokens the model can see (prompt + reply). Ollama's own default can be
        # as low as 2048, and it silently drops the start of longer prompts.
        # Whether it is big enough for a feature is checked by that feature
        # (see app/concepts/prompt.py: prompt_char_budget).
        self.num_ctx = _positive_number(
            "OLLAMA_NUM_CTX", num_ctx or os.getenv("OLLAMA_NUM_CTX", "16384"), int
        )
        self.temperature = _temperature(
            os.getenv("OLLAMA_TEMPERATURE", "0") if temperature is None else temperature
        )
        self.client = client or httpx.Client(timeout=self.timeout)

    def chat_json(self, system: str, user: str, schema: dict, *, num_predict: int | None = None) -> dict:
        """Send one system + user message; return the parsed JSON reply."""
        payload = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "stream": False,
            "format": schema,
            "options": {"temperature": self.temperature, "num_ctx": self.num_ctx},
        }
        if num_predict is not None:
            payload["options"]["num_predict"] = num_predict
        try:
            response = self.client.post(f"{self.base_url}/api/chat", json=payload)
        except httpx.HTTPError as exc:
            raise LLMUnavailableError(f"Could not reach Ollama at {self.base_url}.") from exc
        if response.status_code == 404:
            raise LLMUnavailableError(
                f"Model '{self.model_name}' is not downloaded; run: ollama pull {self.model_name}"
            )
        if response.is_error:
            raise LLMError(f"Ollama returned HTTP {response.status_code}.")
        try:
            return json.loads(response.json()["message"]["content"])
        except (KeyError, TypeError, ValueError) as exc:
            raise LLMError("The model reply was not valid JSON.") from exc
