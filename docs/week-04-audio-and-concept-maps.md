

> Follow-up: see [Week 3–4 collection and audio follow-up](week3-week4-frontend-followup.md) for the additional CSV, collection imports and podcast playback integration. The historical verification below is unchanged.
# Week 4 — Audio and Interactive Concept Maps

Issue: #20
Pull request: #80

## 1. Overview

This implementation introduces CPU-based audio synthesis,
FFmpeg MP3 encoding, browser audio playback, source-linked
transcripts, and interactive React Flow concept maps.

Supported read-aloud sources:

- Selected PDF text.
- Numbered paper sections.
- Entire research papers.

Audio generation is performed asynchronously by the
existing Redis/RQ worker architecture.

The frontend communicates with FastAPI through the
Next.js backend proxy.

## 2. Audio dependencies

The optional audio-worker Docker image includes:

- Python 3.12.
- Piper TTS 1.9.2.
- FFmpeg and FFprobe.
- ONNX Runtime.
- The existing backend application dependencies.

The regular API runtime does not require the optional
Piper installation.

## 3. Voice model acquisition

The research configuration uses the English voice:

en_US-lessac-medium

Two files are required:

- en_US-lessac-medium.onnx
- en_US-lessac-medium.onnx.json

The files must be stored outside the Git repository.

### Windows PowerShell setup

Run from the repository root:

```powershell
$audioDir = "$HOME\Fahemni-audio"

New-Item -ItemType Directory -Force `
    "$audioDir\voices", "$audioDir\output"

docker build --target audio-worker `
    -t fahemni-audio-worker:local ./services/api

docker run --rm `
    -v "${audioDir}:/audio" `
    -w /audio/voices `
    fahemni-audio-worker:local `
    python -m piper_tts.download_voices en_US-lessac-medium
```

Verify both files exist:

```powershell
Get-ChildItem "$audioDir\voices"
```

Configure the host voice directory:

```powershell
$env:PIPER_VOICES_DIR = "$audioDir\voices"
```

The environment variable must be available in the shell
used to run Docker Compose.

Model weights, generated audio, private research papers
and credentials must not be committed.

## 4. Optional Docker Compose configuration

The compose.audio.yaml override enables the real audio
synthesis worker.

The worker uses:

- Build target: audio-worker
- AUDIO_SYNTHESIZER:
  app.audio.piper_synth:create_synthesizer
- PIPER_MODEL_PATH:
  /audio/voices/en_US-lessac-medium.onnx

- PIPER_SECOND_MODEL_PATH (optional):
  the second podcast voice, for example
  /audio/voices/en_US-joe-medium.onnx (CC0 licence).
  Host B and the guest use it. Both voices need the same
  sample rate. Without it, one voice reads every turn and
  announces the speaker.

PIPER_VOICES_DIR identifies the host directory containing
the voice files.

The directory is mounted inside the worker at:

/audio/voices

The mount is read-only.

Validate the combined configuration:

```powershell
docker compose -f compose.yaml `
    -f compose.audio.yaml config --quiet
```

Build and start the services:

```powershell
docker compose -f compose.yaml `
    -f compose.audio.yaml build api worker

docker compose -f compose.yaml `
    -f compose.audio.yaml up -d
```

Apply database migrations according to the existing
database deployment procedure:

```powershell
docker compose exec api alembic upgrade head
```

Verify service status and worker logs:

```powershell
docker compose ps

docker compose logs --tail 50 worker
```

Confirm the configured synthesizer:

```powershell
docker compose exec worker printenv AUDIO_SYNTHESIZER

docker compose exec worker printenv PIPER_MODEL_PATH

docker compose exec worker ffmpeg -version
```

The default Compose configuration remains available for
development and automated testing without enabling Piper.

## 5. Audio API contracts

### Resolve a source

POST /papers/{paper_id}/audio-source

Selection request:

```json
{
  "kind": "selection",
  "page_number": 1,
  "start_offset": 0,
  "end_offset": 20
}
```

Section request:

```json
{
  "kind": "section",
  "page_number": 1,
  "heading_offset": 0
}
```

Offsets are Unicode code-point offsets into the
original stored passage.

End offsets are exclusive.

Offsets shown above are illustrative and must match
the actual stored document.

The response contains resolved text and source slices.

### Create an audio record

POST /papers/{paper_id}/audio-records

The read-aloud request contains:

- request_key
- kind
- source_kind
- text
- sources
- generation

Each source identifies a stored page, source ID,
start offset and end offset.

The source text must match the original stored passages.

The same request key and identical payload can be reused
when the outcome of a request is uncertain.

The frontend does not regenerate request keys for an
uncertain creation retry.

### Dispatch generation

POST /audio-records/{audio_id}/run

Enqueues a persisted audio generation request.

### Generation progress

GET /audio-records/{audio_id}/progress

The frontend polls for queued, started, finished
or failed status.

Progress includes completed sources, total sources,
percentage, attempts and available error information.

### Retrieve audio metadata

GET /audio-records/{audio_id}

Returns recording metadata, source snapshots, transcript,
timing segments and content URL when available.

### List saved recordings

GET /papers/{paper_id}/audio-records

Returns recordings associated with the requested paper.

### Retrieve encoded audio

GET /audio-records/{audio_id}/content

Completed Piper recordings use audio/mpeg.

The existing content endpoint supports HTTP byte-range
requests for browser media playback.

### Retry failed generation

POST /audio-records/{audio_id}/retry

Retries a failed recording using its saved inputs.

### Recover interrupted audio jobs

POST /audio-jobs/recover

Recovery is provided by the existing audio job
orchestration layer.

## 6. Audio processing

The optional Piper synthesizer:

1. Validates the supplied read-aloud input.
2. Loads the configured ONNX voice.
3. Synthesizes each source passage.
4. Combines compatible WAV frames.
5. Calculates source-level timing segments.
6. Encodes MP3 using FFmpeg.
7. Returns encoded audio and transcript metadata to
   the existing persistence workflow.

Speech input whitespace is normalized when necessary.
Original source text remains available in the transcript.

MP3 encoding uses a 64 kbps target bitrate.

The frontend provides:

- Play and pause.
- Seeking.
- Volume control.
- Playback speed adjustment.
- Timestamp-based transcript navigation.
- Active transcript segment highlighting.
- Saved recording selection.
- Generation progress and retry controls.

## 7. Concept maps

Interactive concept maps use React Flow.

The frontend converts backend concept IDs, prerequisite
relationships and learning order into graph nodes and edges.

Features include:

- Interactive nodes.
- Zooming and panning.
- Fit-to-view controls.
- Concept selection and details.
- Learning-order presentation.
- Saved graph retrieval.
- Isolation between research papers.

Prerequisite edges point toward dependent concepts.

## 8. Known limitations

- The configured Piper voice produces English speech.
- Read-aloud synthesis is not conversational podcast
  generation.
- The current Piper adapter accepts read_aloud requests.
- Podcast script generation and synthesis compatibility
  must be verified separately against latest main.
- PDF text matching normalizes whitespace but does not
  resolve every ligature, hyphenation or extraction issue.
- Ambiguous and unmatched selections are rejected.
- Section detection depends on recognizable numbered
  headings. Users should review resolved section previews.
- Transcript timestamps correspond to source segments,
  not individual words.
- The frontend checks a maximum of 200,000 Unicode
  characters and 500 source slices per request.
- Encoded audio is subject to the 25 MiB storage limit.
- Long-document processing is CPU- and memory-dependent.
- The configured RQ worker timeout limits job execution.
- The sample runtime measurements are not a load test
  or a general performance guarantee.

## 9. Licensing and deployment restrictions

Piper engine licensing is separate from voice licensing.

The Piper GPL implementation is available at:

https://github.com/OHF-Voice/piper1-gpl

Engine licensing and distribution obligations must be
reviewed before distributing a derived application
or container image.

The selected voice model card is available at:

https://huggingface.co/rhasspy/piper-voices/blob/main/en/en_US/lessac/medium/MODEL_CARD

The Lessac training corpus has research-use restrictions
that affect potential commercial deployment.

This configuration is intended for the project's
academic research evaluation.

Commercial deployment must not be assumed to be
permitted. Appropriate model rights and engine license
compliance must be established first.

Voice licensing guidance:

https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/LICENSING.md

## 10. Automated verification

Frontend:

```powershell
cd apps/frontend

npx tsc --noEmit
npm run lint
npm test
npm run build
```

The PR #80 independent review reported:

| Test suite | Passed |
|---|---:|
| Frontend | 60/60 |
| Piper synthesis | 16/16 |
| Audio backend | 53/53 |
| Concept map backend | 110/110 |
| Total unique tests | 239/239 |

The same review reported:

- TypeScript validation passed.
- ESLint passed.
- Production frontend build passed.
- PostgreSQL migrations passed.
- Production dependency audit reported zero vulnerabilities.
- GitHub CI passed 16/16 checks.
- Optional Docker Compose validation passed.

These results describe the reviewed PR revision.
Final results must be checked again after subsequent
changes.

Mocked synthesis tests validate adapter behavior but
do not establish actual audible speech generation.

## 11. Reproducible real audio verification

Use only synthetic text or the repository's sample
research paper.

Generate a WAV file:

```powershell
$audioDir = "$HOME\Fahemni-audio"

docker run --rm `
    -v "${audioDir}:/audio" `
    fahemni-audio-worker:local `
    python -m piper_tts `
    -m /audio/voices/en_US-lessac-medium.onnx `
    -f /audio/output/test.wav `
    -- "Welcome to Fahemni. The proposed model improves classification performance using machine learning."
```

Encode MP3:

```powershell
docker run --rm `
    -v "${audioDir}:/audio" `
    fahemni-audio-worker:local `
    ffmpeg -y `
    -i /audio/output/test.wav `
    -codec:a libmp3lame -b:a 64k `
    /audio/output/test.mp3
```

Inspect the encoded stream:

```powershell
docker run --rm `
    -v "${audioDir}:/audio" `
    fahemni-audio-worker:local `
    ffprobe -v error `
    -show_entries stream=codec_name `
    -show_entries format=duration,size `
    -of json /audio/output/test.mp3
```

Listen to the generated recording:

```powershell
Start-Process "$audioDir\output\test.mp3"
```

Expected:

- Valid MP3 audio stream.
- Positive duration and file size.
- Audible speech matching the supplied text.

## 12. Browser acceptance procedure

Start the frontend:

```powershell
cd apps/frontend
npm run dev
```

Open:

http://localhost:3000/workspace

Upload the repository fixture:

services/api/tests/fixtures/sample_concept_paper.pdf

Verify:

| Scenario | Expected behavior |
|---|---|
| Entire paper | Audio generated from stored paper text |
| Selected text | Exact source preview and matching audio |
| Numbered section | Resolved section preview and matching audio |
| Generation progress | Status and progress displayed |
| Loading | Controls reflect loading or processing state |
| Playback | Audible speech is played |
| Pause | Playback stops at the current position |
| Seeking | Playback moves to the selected timestamp |
| Speed | Playback rate can be changed |
| Transcript | Current source segment is highlighted |
| Timestamp navigation | Clicking a segment seeks the recording |
| Saved recording | Recording can be retrieved again |
| Paper replacement | Previous paper data is not displayed |
| Concept graph | Nodes and prerequisite edges are rendered |
| Zoom and pan | Graph navigation responds correctly |
| Fit view | Graph fits the available viewport |
| Invalid source | Useful validation error is displayed |
| Generation failure | Error is visible and retry is available |

Use an isolated test environment for deliberately
induced worker or synthesis failures.

Do not interrupt a shared production worker.

## 13. Deployment procedure

1. Review the current branch and upstream compatibility.
2. Verify engine and voice licensing for the deployment.
3. Back up the database.
4. Provision the model files outside the repository.
5. Configure PIPER_VOICES_DIR.
6. Validate the optional Compose configuration.
7. Build the required API and audio worker images.
8. Start the services and apply required migrations.
9. Confirm API and worker readiness.
10. Build and deploy the frontend.
11. Perform real audio and concept-map smoke tests.
12. Confirm saved recordings and error handling.

The optional synthesis worker must use a configuration
compatible with the audio request types enabled in
the deployment.

## 14. Release notes

### Added

- Optional CPU-based Piper synthesis worker.
- FFmpeg MP3 encoding.
- Whole-paper, selected-text and section read-aloud.
- Source previews and exact Unicode offset matching.
- Browser media playback and speed controls.
- Timestamp-linked transcript navigation.
- Saved audio recording retrieval.
- Generation progress and retry interface.
- Interactive React Flow concept maps.
- Audio source-matching and synthesis tests.

### Configuration

Real synthesis requires the optional audio Compose
override and externally provisioned voice files.

### Compatibility

The default runtime remains available without the
optional synthesis dependencies.

Podcast runtime compatibility must be recorded after
verification against latest main.

### Security and privacy

Do not commit private PDF documents, generated recordings,
model binaries, database dumps, access tokens or
environment credentials.
