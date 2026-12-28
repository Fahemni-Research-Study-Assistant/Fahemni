# Concept graph: prerequisites, relevance and learning order

Week 2, GitHub #8 (owner: Rama). For a stored paper, Fahemni finds the key concepts,
links each one to quotes from the paper, works out which concepts must be learned
before others, scores how relevant each one is, and returns a learning order.

## Flow

```text
POST /papers/{paper_id}/concept-graph
  -> load the paper's passages from PostgreSQL
  -> prompt Qwen through Ollama (reply constrained to a JSON schema)
  -> check every concept against the paper (grounding)
  -> score relevance and order concepts (plain Python)
  -> validate against ConceptGraph schema 1.1 and return it
```

| File | Role |
|---|---|
| `services/api/app/llm/ollama.py` | Shared Ollama client (any feature can use it) |
| `services/api/app/concepts/prompt.py` | Concept prompt (`PROMPT_VERSION`) and the reply format |
| `services/api/app/concepts/grounding.py` | Finds each quote in the text sent to the model |
| `services/api/app/concepts/builder.py` | Per-concept validation, grounding and graph assembly |
| `services/api/app/concepts/ordering.py` | Relevance score and prerequisite-first order |
| `services/api/app/concepts/contract.py` | ConceptGraph schema 1.1 |
| `services/api/app/routers/concepts.py` | The endpoint |
| `services/api/scripts/concept_graph_demo.py` | Command-line demo on any PDF |

## API

`POST /papers/{paper_id}/concept-graph`

| Status | Meaning |
|---|---|
| 200 | ConceptGraph JSON (below) |
| 404 | Paper not found |
| 500 | Server configuration error: `OLLAMA_NUM_CTX`, `OLLAMA_TIMEOUT` or `CONCEPT_MAX_PROMPT_CHARS` is invalid or cannot fit (the message names the setting) |
| 502 | The model replied, but nothing valid could be built from it (bad format, empty fields, no grounded concept). Never a raw validation error |
| 503 | Database unreadable, Ollama not running, or the model not downloaded |

```json
{
  "schema_version": "1.1",
  "paper_id": "…",
  "model": "qwen2.5:3b",
  "concepts": [
    {
      "concept_id": "vectors",
      "label": "Vectors",
      "explanation": "…",
      "explanation_origin": "additional_background",
      "relevance": "…",
      "relevance_score": 0.43,
      "evidence": [{"paper_id": "…", "passage_id": "…", "page": 1, "quote": "…"}]
    }
  ],
  "edges": [{"prerequisite_id": "vectors", "dependent_id": "attention"}],
  "learning_order": ["vectors", "attention"],
  "warnings": []
}
```

Schema 1.1 is the Week 1 contract (`backend/src/validators/concept_graph.py`, 1.0)
plus `relevance_score`, `model` and `warnings`.

### Compatibility with schema 1.0

1.1 only **adds** fields: every 1.0 field keeps its name, type and validation rules
(unique IDs, evidence from the same paper, prerequisites before dependents). But the 1.0
contract forbids unknown fields and accepts only `schema_version: "1.0"`, so it rejects
a raw 1.1 graph. For a 1.0 consumer, use `to_schema_1_0()` in
`app/concepts/contract.py`, which removes the added fields and sets the version. No code
reads concept graphs yet; the only 1.0 consumer is the Week 1 contract itself.
`tests/unit/test_concept_schema_compat.py` checks the converted output against the real
1.0 contract.

## Workspace panel and cancellation

The workspace **Concepts** panel (`apps/frontend/app/workspace/components/ConceptsPanel.tsx`)
loads the saved graph when a paper opens, and calls this endpoint only when the student
clicks **Build**. It then saves the result with `PUT /papers/{paper_id}/saved-concept-graph`.
Arrows point from a prerequisite to the concept that depends on it.

**Cancel** (and opening another paper) stops the browser from waiting. It does not stop
the work on the server:

- The endpoint is synchronous and does not check whether the client disconnected, so the
  Ollama call continues until it finishes or reaches `OLLAMA_TIMEOUT` (600 s by default).
- The late result is discarded. The endpoint itself saves nothing, and the panel does not
  send the `PUT`, so a previously saved graph stays unchanged.
- The model stays busy meanwhile. A new build, or any other feature using Ollama, can wait
  for it, and cancelling repeatedly can leave several calls waiting.
- Cancel is offered while the graph is being built, not during the short save that follows.

Really stopping the work needs a background job that can be cancelled (see Known
limitations).

## Grounding rules

The model's reply is only a draft. Each quote is searched for in the whole paper
(`app/concepts/grounding.py`), because small models often cite the passage next to
the right one; the page returned is where the quote really is. Matching ignores case,
spacing, line breaks, hyphens and curly quotes, and accepts near-exact copies (≥ 90 %
similar). The stored quote is always the paper's own words, cut at word boundaries.

Quotes are only checked against the text **actually sent to the model**: if a passage
is cut to fit the context, its cut-off part cannot be used as evidence.

The reply is validated **item by item** (`parse_reply` in `prompt.py`): a concept or link
with a missing field, a wrong type or an invalid value is dropped with a warning, and the
rest of the reply is still used. Only a reply that is not an object with a `concepts`
list is rejected as a whole (502).

These are dropped and listed in `warnings`: malformed concepts or links; quotes not found
in the sent text; concepts whose explanation or relevance is not a real sentence (empty,
fewer than 4 words, only a passage reference such as `P1:1` or `page 4`, or just the
concept name); concept names that are instruction words (such as "prerequisite");
concepts left without evidence; links to unknown concepts; self-links; links removed to
break cycles; links between concepts that no sentence names together. Links that contradict
the paper's own explanation are turned around. If no valid concept remains, the request fails with 502.

The prompt (`concepts-v4`) describes each field, says explanations must never contain
passage labels, and includes a complete example reply from a different subject.

A second question (`concept-links-v1`) then asks what each kept concept needs; see
`week6-extraction-concept-fixes.md`.

Passages are labelled `P1`, `P2`, … in the prompt (small models copy long UUIDs
badly) and mapped back to the real passage IDs in the result. The reply schema
sent to Ollama requires at least one evidence item per concept.

Note: the check proves a quote exists in the paper, not that the quote is about
that concept. Measuring that needs the hand-labelled evaluation set.

## Relevance score (0–1)

`0.6 × importance (model's 1–5 rating) + 0.25 × evidence count (capped at 3) + 0.15 × share of dependents`

## Learning order

A concept is placed only after all its prerequisites. Among concepts that are ready,
the one that unlocks the most others goes first, then the more relevant one. If the
links form a cycle, the concept with the fewest unmet prerequisites is released and
those links are dropped.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `OLLAMA_URL` | `http://127.0.0.1:11434` | Ollama server |
| `OLLAMA_MODEL` | `qwen2.5:3b` | Model (Rana's Week 1 development baseline) |
| `OLLAMA_TIMEOUT` | `600` | Seconds per model call |
| `OLLAMA_NUM_CTX` | `16384` | Tokens the model can see (prompt + reply). Ollama's own default can be 2048 and it silently drops the start of longer prompts |
| `CONCEPT_MAX_PROMPT_CHARS` | from `OLLAMA_NUM_CTX` | Paper text sent to the model: `(num_ctx − 3000) × 3.5` characters (≈ 46,800 at 16,384). Can only lower the budget |

### Context budget rules

3,000 tokens are reserved for the instructions and the reply, and at least 500 tokens of
paper text are needed. Settings that cannot work are rejected with a clear message
(HTTP 500 from the API, "Configuration error" from the demo):

- `OLLAMA_NUM_CTX` below 3,500, zero, negative or not a number
- `CONCEPT_MAX_PROMPT_CHARS` below 1,750, not a whole number, or larger than what
  `OLLAMA_NUM_CTX` holds (e.g. more than 18,172 characters at `OLLAMA_NUM_CTX=8192`)

### Truncation

Passages are added in page order. A passage that only partly fits is cut at a word
boundary (only if at least 200 characters fit) and reported as
`Page N was cut to X of Y characters to fit the model context.`; any later passages are
not sent and reported as `Only K of N passages fit the model context; M were not sent.`

## Run it

```powershell
ollama pull qwen2.5:3b
cd services/api
..\..\.venv\Scripts\python -m scripts.concept_graph_demo path\to\paper.pdf --out graph.json
```

Through the API (local `uvicorn`, PostgreSQL running, migrations applied):

```powershell
curl.exe -F "file=@paper.pdf;type=application/pdf" http://localhost:8000/papers
curl.exe -X POST http://localhost:8000/papers/PAPER_ID/concept-graph
```

## Tests

From `services/api`. The model is faked, so no Ollama or GPU is needed;
`test_concept_api.py` needs PostgreSQL like the other API tests.

```powershell
python -m pytest tests/test_concept_ordering.py tests/test_concept_builder.py tests/test_concept_grounding.py tests/test_concept_prompt.py tests/test_concept_reply_validation.py tests/test_concept_api.py -v
```

Real-model check (opt-in, skipped in CI; needs Ollama and `qwen2.5:3b`):

```powershell
$env:RUN_OLLAMA_TESTS = "1"; python -m pytest tests/test_concept_ollama_e2e.py -v -s
```

A recorded end-to-end run (graph, time, grounding results, warnings) is in
[concept-graph-e2e/](concept-graph-e2e/README.md).

## Known limitations

- **Runs during the request.** A 3B model on CPU can take a minute or more. Moving it
  to the RQ worker fits with the batch work in Week 3 (#13).
- **Cannot be cancelled on the server.** See Workspace panel and cancellation.
- **Not saved by this endpoint.** Every call rebuilds the graph; the client saves it through
  `PUT /papers/{paper_id}/saved-concept-graph`.
- **Long papers are truncated** to the character budget, with warnings (see Truncation).
  A 10-page paper (~29,000 characters, ~7,400 tokens) fits. Retrieval (#7, Rana) should
  pick the best passages instead.
- **One passage per page** today, so evidence points to a page, not a paragraph.
- **Docker:** inside Compose the API needs `OLLAMA_URL=http://host.docker.internal:11434`
  to reach Ollama on the host. Not added yet; agree with the Compose owner (Rawan).
- **Links are not always right.** Scores against hand-labelled graphs:
  `concept-map-evaluation.md` (Week 4) and `week6-extraction-concept-fixes.md` (Week 6).
- **Shared client:** `app/llm/ollama.py` should become the one Ollama client for the
  project; agree with Rana before Q&A adds another.
