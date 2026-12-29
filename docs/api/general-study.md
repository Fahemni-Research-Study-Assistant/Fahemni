# General study mode (Week 6, Issue #26)

## Scope

`POST /study/ask` answers general study questions without a selected paper. It uses the configured Ollama model directly; no PDF, paper ID, PostgreSQL query, embeddings, or FAISS retrieval are required by this endpoint. Responses are explicitly labeled `general_knowledge`, with an empty citations array. Answers are not source-verified and may be inaccurate. Users needing paper-grounded citations should use `POST /papers/{paper_id}/ask` instead.

## Request and response

Request: `{"question":"Explain the difference between supervised and unsupervised learning"}`.

Response (illustrative only): `{"mode":"general_knowledge","answer":"...","citations":[],"model_name":"qwen2.5:3b"}`.

Validation: missing, blank or over-2000-character questions, and unknown request keys, produce HTTP 422. Invalid model configuration produces 500; unavailable Ollama produces 503; invalid or unusable model output produces 502. Error responses deliberately omit underlying service details.

## Configuration and test

The endpoint uses the existing `OLLAMA_URL`, `OLLAMA_MODEL`, `OLLAMA_TIMEOUT`, and `OLLAMA_NUM_CTX` settings. To run live, start Ollama and download the configured model. No new environment variables or database migrations are introduced.

From `services/api`: `python -m pytest tests/test_general_study_api.py -v`, followed by `python -m pytest tests/ -q`.

For a manual smoke test, run the API and POST `/study/ask` with the JSON request above. Automated tests mock Ollama and do not require network inference.

## Limitations

The workspace provides a General Study panel that calls this endpoint through `/backend/study/ask`. The panel is available without selecting or uploading a paper. It validates the response, displays the model name and explicitly distinguishes general knowledge from paper-grounded evidence. Cancelling a browser request does not guarantee cancellation of server-side inference. General-mode output is not grounded in a PDF, has no verified citations, and must not be presented as retrieved research evidence. The endpoint is synchronous and inherits existing Ollama timeouts; deployment security controls and usage quotas remain the responsibility of the host application.
