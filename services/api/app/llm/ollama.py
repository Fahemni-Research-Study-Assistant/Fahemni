"""Minimal Ollama client that asks for a JSON reply matching a schema.

Default model is qwen2.5:3b, the development baseline benchmarked in
ai-models/inference/benchmark_result.md. Override with OLLAMA_MODEL.
"""

import json
import os

import httpx


class LLMError(RuntimeError):
    """The model replied, but the reply could not be used."""


class LLMUnavailableError(LLMError):
    """Ollama could not be reached, or the model is not downloaded."""


class OllamaClient:
    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        timeout: float | None = None,
        num_ctx: int | None = None,
        client: httpx.Client | None = None,
    ):
        self.base_url = (base_url or os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")).rstrip("/")
        self.model_name = model or os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
        self.timeout = timeout or float(os.getenv("OLLAMA_TIMEOUT", "600"))
        # Tokens the model can see (prompt + reply). Ollama's own default can be
        # as low as 2048, and it silently drops the start of longer prompts.
        self.num_ctx = num_ctx or int(os.getenv("OLLAMA_NUM_CTX", "16384"))
        self.client = client or httpx.Client(timeout=self.timeout)

    def chat_json(self, system: str, user: str, schema: dict) -> dict:
        """Send one system + user message; return the parsed JSON reply."""
        payload = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "stream": False,
            "format": schema,
            "options": {"temperature": 0, "num_ctx": self.num_ctx},
        }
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
