
# Week 4 — Runtime Verification

Issue: #20
Pull request: #80

## Environment

Verification date: December 25–26, 2026

- Windows with Docker Desktop
- FastAPI backend
- PostgreSQL 17
- Redis 7
- RQ 2.12.0
- Piper TTS 1.9.2
- English Lessac medium ONNX voice
- FFmpeg MP3 encoding
- React Flow frontend

## Service readiness

| Service | Observed result |
|---|---|
| API | Healthy |
| PostgreSQL | Healthy |
| Redis | Healthy |
| RQ worker | Running |

The real worker configuration was confirmed:

AUDIO_SYNTHESIZER:
app.audio.piper_synth:create_synthesizer

PIPER_MODEL_PATH:
/audio/voices/en_US-lessac-medium.onnx

## Real Piper and FFmpeg verification

The test used synthetic research-related text.

| Metric | Observed result |
|---|---:|
| Original WAV size | 234540 bytes |
| Encoded MP3 size | 43301 bytes |
| Audio duration | 5.381224 seconds |
| File size reduction | 81.54% |
| FFprobe codec | mp3 |

The generated speech was manually played and heard.

FFprobe output:

```json
{
  "streams": [
    {
      "codec_name": "mp3"
    }
  ],
  "format": {
    "duration": "5.381224",
    "size": "43301"
  }
}
```

These results establish real speech synthesis and MP3
encoding rather than mocked synthesis alone.

## End-to-end worker verification

Two successful audio generation jobs were observed
in the RQ worker logs.

| RQ job identifier | Execution time | Result |
|---|---:|---|
| c3f38520-9c18-4146-a04b-0b5eaa651f8d | 22.903757 s | Job OK |
| deba74b2-eb17-4801-b919-4fad19119773 | 6.238659 s | Job OK |

The first recording had an observed browser playback
duration of approximately 125 seconds.

Its approximate generation speed was 5.46 times
realtime.

These are individual development smoke-test results,
not generalized performance benchmarks.

## Manual browser verification

The following scenarios were reported successful
during implementation:

| Scenario | Result |
|---|---|
| Entire-paper read-aloud | PASS |
| Selected-text read-aloud | PASS |
| Numbered section read-aloud | PASS |
| Source preview | PASS |
| Audible browser playback | PASS |
| Play and pause | PASS |
| Seeking | PASS |
| Playback speed adjustment | PASS |
| Volume control | PASS |
| Transcript timestamp navigation | PASS |
| Active transcript highlighting | PASS |
| Paper isolation | PASS |
| React Flow graph rendering | PASS |
| Graph zooming | PASS |
| Graph panning | PASS |
| Fit-to-view controls | PASS |
| Concept selection and details | PASS |

These results describe manual development verification.

Reproduction procedures are provided in
week-04-audio-and-concept-maps.md.

## Independent PR verification

The independent PR #80 review reported:

- Frontend: 60/60 tests passed.
- Piper synthesis: 16/16 tests passed.
- Audio backend: 53/53 tests passed.
- Concept map backend: 110/110 tests passed.
- Total: 239 unique automated tests passed.
- GitHub CI: 16/16 checks passed.
- TypeScript, ESLint and production build passed.
- PostgreSQL migrations passed.
- Production dependency audit: zero vulnerabilities.

## Saved-recording persistence verification

Verified: December 26, 2026.

A completed recording was successfully retrieved
through both paper-scoped and individual audio APIs.

- Paper-scoped recording listing: PASS.
- Individual recording retrieval: PASS.
- RQ job status: finished.
- Browser refresh persistence: PASS.
- Recording remained available after refreshing
  the browser and reopening the same paper.
- Browser playback after refresh: PASS.
- Media type: audio/mpeg.
- Encoded size: 705,767 bytes.
- Transcript segments: 3.

Paper ID:
020f75a6-b5eb-48e7-8504-d4e73012c9f7

Audio ID:
4b97519b-8209-4df2-87dc-f30819cce38c

## Audio generation progress and loading verification

Verified: December 26, 2026.

During initial browser verification, the audio generation progress remained at 0% until completion.

The worker heartbeat configuration was updated to persist progress more frequently.

Implementation commit: `6099d32`

Following the fix, real audio generation was verified again through the browser.

| Scenario | Observed result |
|---|---|
| Audio generation loading state | PASS |
| Generation controls disabled during processing | PASS |
| Intermediate progress reporting | PASS |
| Observed progress | 0% → 67% → 100% |
| Generation completion | PASS |

Progress is reported at source-processing boundaries and is not a continuous estimate of remaining synthesis time.

## Post-integration automated verification

After integrating upstream audio and podcast changes:

- Backend audio job, persistence and podcast generation tests: 92 passed.
- Frontend automated tests: 60 passed.
- TypeScript validation: passed.
- ESLint validation: passed.
- Production frontend build: passed.

These results are separate from the original independent review's 239 unique automated tests and should not be added to that total.

Automated backend coverage includes temporary failure handling, automatic retry, manual retry, permanent errors and invalid transcript handling.

Live browser failure and retry behavior has not yet been independently reproduced.

## Podcast compatibility

The upstream podcast implementation was integrated from main, and the podcast generation contract tests passed.

The current real Piper adapter supports read-aloud synthesis. Real podcast audio synthesis remains unsupported by this adapter.

Podcast script-generation compatibility and real podcast speech synthesis are distinct capabilities. Successful automated contract tests do not establish end-to-end real podcast audio generation.

This limitation remains subject to reviewer acceptance or additional implementation.

## Final branch verification

Verified: December 28, 2026.

- Remote branch commit: `28a6ccf`.
- Latest fetched main: `a07ca23`.
- Commits behind main: 0.
- Branch-wide whitespace validation: passed.
- Original trailing whitespace issue: corrected in commit `1d6df8a`.
- Documentation updates: committed and pushed.

Validation command:

```bash
git diff --check origin/main...origin/feat/issue-20-audio-and-concept-maps
```

The command completed without reporting whitespace errors.

## Remaining verification and approval

The following items remain outstanding:

- Live browser failure and retry verification.
- Reviewer acceptance or implementation of real podcast synthesis compatibility.
- GitHub CI verification following the final documentation update.
- Final reviewer approval.

Real read-aloud speech synthesis, FFmpeg encoding, browser playback, transcript synchronization, generation progress, audio persistence and React Flow interaction have already been verified.
