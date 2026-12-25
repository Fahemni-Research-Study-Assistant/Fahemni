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
