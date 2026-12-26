# Week 4 — Rana: podcast scripts and transcript grounding

## Scope delivered

- Added three structured podcast formats: two-host conversation, host/guest interview, and single-narrator lecture.
- Added paper-scoped script generation using the shared Ollama client and stored paper passages.
- Required at least one evidence quote per generated segment and validated each quote against the exact passage label supplied to the model.
- Returned canonical evidence quotes, page/source metadata, ordered source positions, and a transcript suitable for the audio pipeline.
- Added completion-time evidence validation for podcast transcripts against immutable `AudioSource` snapshots. Read-aloud remains governed by exact transcript/input equality.
- Recorded model ID, provider, temperature, context size, prompt version/hash, input hash, passage/context counts, duration request, and latency in generation metadata and structured logs.

## Verification

Run from the repository root:

```powershell
$env:DATABASE_URL = "sqlite://"
python -m pytest tests/unit/test_podcast_generation.py -q
python -m compileall -q services/api/app/audio_podcast.py services/api/app/audio_schemas.py services/api/app/services/audio_store.py services/api/app/routers/podcast.py
```

The unit suite covers all three modes, speaker-role constraints, unsupported quotations, unknown passage labels, empty papers, API handler behavior, podcast completion evidence, read-aloud compatibility, model settings and temperature bounds.

For a live local smoke test, start the API and Ollama, then submit `POST /papers/{paper_id}/podcast-script` with each mode. Confirm the response's `generation` object and that every segment has evidence whose quote occurs on the referenced page. Then pass each segment's `text`, `source_positions`, and `evidence` into the audio completion contract; unsupported evidence must return HTTP 422.

## Limitations and integration boundaries

- Quote validation proves that the quote exists in the cited source passage; it does not prove semantic entailment of the complete spoken paraphrase.
- Script generation is synchronous; durable audio job orchestration, TTS rendering and browser playback are separate Week 4 workstreams.
- Full live API/TTS/browser integration must be verified with the team's configured database, Ollama model and audio runtime.

### PR #81 review follow-up (V6)

The review changes add a heuristic directional/negation contradiction guard and regression cases, and enforce the calculated character budget before each model call, including retries. Oversized prompts trigger extractive fallback. These safeguards do not establish general semantic entailment or exact tokenizer-level limits.

Local Windows verification (25 December 2026):

- Podcast regression suite: 40 passed (31 existing, 9 additional).
- Full `tests/unit` suite: 233 passed, one MLflow/SQLAlchemy deprecation warning, before the lint-only corrections.
- Ruff on the implementation, podcast tests and evaluation script: all checks passed after corrections; podcast tests rerun: 40 passed.
- `git diff --check`: no whitespace errors; Windows LF/CRLF conversion warnings only.

#### Live Ollama evaluation

One run per mode using `sample_concept_paper.pdf` (three pages), `qwen2.5:3b`, temperature 0.2, context 4096, prompt version `podcast-script-v6`, requested duration 3 minutes. Reproduce from the repository root with Ollama running:

```powershell
python ai-models/inference/evaluate_week4_podcast.py --model qwen2.5:3b --num-ctx 4096
```

Raw results: [live-results.json](../../evaluation/week4-podcast/live-results.json). The duration criterion is 337–562 words at an assumed 150 words/minute; it is not measured audio duration.

| Mode | Valid evidence quotes | Words | Estimated minutes | Latency (s) | Strategy |
| --- | ---: | ---: | ---: | ---: | --- |
| lecture | 24/24 | 350 | 2.33 | 16.13 | `extractive_fallback` |
| interview | 30/30 | 390 | 2.60 | 10.69 | `extractive_fallback` |
| two_host | 24/24 | 350 | 2.33 | 6.00 | `extractive_fallback` |

All three modes returned transcripts and passed the duration criterion. All 78 evidence occurrences matched their cited passage text according to the evaluator (including repeated quotes). Accepted LLM scripts: 0/3; whole-script extractive fallback: 3/3. Mean generation latency: 10.94 seconds. These are single-fixture observations, not general performance estimates.

#### Transcript review and rejection analysis

- Lecture: coherent introductory overview of neural networks, loss, gradient descent, learning rate, backpropagation and overfitting. The model draft was rejected for an unsupported comparison and then an unfinished sentence.
- Interview: understandable question/answer structure, but generic questions and source-reading answers sound mechanical. Rejections included host-question structure, missing evidence terms and potential contradictory polarity.
- Two-host: alternating roles are present, but the result resembles a lecture split between speakers rather than a natural discussion. Rejections included section length (309 words against a 150-word target) and potential contradictory polarity.

Review of the returned transcripts against their included evidence found no apparent unsupported technical claims. This is a qualitative transcript assessment, not an independent human review of the full PDF or a semantic entailment benchmark. The raw evaluator's `human_quality_review` remains `pending`. Rejected draft text was not retained, so polarity false positives cannot be ruled out.

#### Remaining limitations and follow-up

V6 discards the complete draft when a section exhausts its retries. The fallback protects source fidelity but limits conversational quality; the live run does not demonstrate successful LLM-written scripts. Section-level fallback and more precise contradiction diagnostics are proposed follow-up work, not implemented in this PR review correction. Full API/TTS/browser integration and actual spoken duration were not tested by this evaluation. Reviewer acceptance remains pending.
