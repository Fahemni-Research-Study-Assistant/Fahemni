"""The model behind the workspace chat, the jargon and the comparison table.

Podcasts, concept maps and the Week 6 evaluation keep OLLAMA_MODEL, so their measured
results stay valid.
"""

import os

import httpx

from app.llm.ollama import LLMError, LLMUnavailableError, OllamaClient

DEFAULT_CHAT_MODEL = "qwen3.5:4b"  # understands Egyptian Arabic and Franco; see docs/api/paper-chat.md
KEEP_LOADED = "30m"  # loading takes 10 to 60 seconds; Ollama still unloads it when another model needs the space


class _DirectAnswers(httpx.Client):
    """Newer Qwen models think for a long time first; a waiting reader needs the answer."""

    def post(self, url, *, json=None, **kwargs):
        return super().post(url, json={"keep_alive": KEEP_LOADED, **(json or {}), "think": False}, **kwargs)


class ChatModel(OllamaClient):
    def __init__(self, client: httpx.Client | None = None):
        super().__init__(
            model=os.getenv("CHAT_MODEL") or DEFAULT_CHAT_MODEL,
            # Room for about six pages of a paper; more would leave a small GPU.
            num_ctx=os.getenv("CHAT_NUM_CTX") or "8192",
            client=client,
        )
        if client is None:
            self.client.close()
            self.client = _DirectAnswers(timeout=self.timeout)

    def chat_json(self, system, user, schema, *, num_predict=600):
        try:
            return super().chat_json(system, user, schema, num_predict=num_predict)
        except LLMUnavailableError as exc:
            standard = os.getenv("OLLAMA_MODEL") or "qwen2.5:3b"
            # No cause: Ollama runs, but this model was not downloaded.
            if exc.__cause__ is not None or self.model_name == standard:
                raise
            self.model_name = standard
            return super().chat_json(system, user, schema, num_predict=num_predict)

    def chat_text(self, system: str, user: str, *, picture: str | None = None, num_predict: int = 600) -> str:
        """A reply in plain text: formulas in LaTeX lose their backslashes inside JSON.

        ``picture`` is a base64 PNG or JPEG. The standard model cannot see, so there is no fallback for it.
        """
        message = {"role": "user", "content": user}
        if picture:
            message["images"] = [picture]
        payload = {
            "messages": [{"role": "system", "content": system}, message],
            "stream": False,
            "options": {"temperature": self.temperature, "num_ctx": self.num_ctx, "num_predict": num_predict},
        }
        standard = os.getenv("OLLAMA_MODEL") or "qwen2.5:3b"
        for name in [self.model_name] if picture else dict.fromkeys([self.model_name, standard]):
            try:
                response = self.client.post(f"{self.base_url}/api/chat", json={"model": name, **payload})
            except httpx.HTTPError as exc:
                raise LLMUnavailableError(f"Could not reach Ollama at {self.base_url}.") from exc
            if response.status_code != 404:
                break
        else:
            raise LLMUnavailableError(f"Model '{self.model_name}' is not downloaded.")
        if response.is_error:
            raise LLMError(f"Ollama returned HTTP {response.status_code}.")
        self.model_name = name
        try:
            data = response.json()
            text = data["message"]["content"].strip()
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise LLMError("The model reply could not be read.") from exc
        if data.get("done_reason") == "length":
            # Cut off at the limit: end with the last full sentence.
            text = text[: max(text.rfind(mark) for mark in (". ", ".\n", "؟", "۔")) + 1] or text
        if not text:
            raise LLMError("The model reply was empty.")
        return text


class ExtractionModel(ChatModel):
    """Fills the comparison table. The same model and size as the chat, so it stays loaded."""

    small_questions = True  # read by app/extraction/worker.py

    def __init__(self, client: httpx.Client | None = None):
        super().__init__(client)
        self.model_name = os.getenv("EXTRACTION_MODEL") or self.model_name
