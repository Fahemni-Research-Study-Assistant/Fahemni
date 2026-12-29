# Week 4 — Runtime Verification

> Follow-up: see [Week 3–4 collection and audio follow-up](week3-week4-frontend-followup.md) for the additional CSV, collection imports and podcast playback integration. The historical verification below is unchanged.

Issue: #20
Pull request: #80

## Environment

Verification period: December 25–28, 2026.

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
| Frontend | Running |

The real worker configuration was confirmed:

```text
AUDIO_SYNTHESIZER=app.audio.piper_synth:create_synthesizer
PIPER_MODEL_PATH=/audio/voices/en_US-lessac-medium.onnx
```

## Real Piper and FFmpeg verification

The test used synthetic research-related text.

| Metric | Observed result |
|---|---:|
| Original WAV size | 234,540 bytes |
| Encoded MP3 size | 43,301 bytes |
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

These results establish real speech synthesis and MP3 encoding rather than mocked synthesis alone.

## End-to-end worker verification

Two successful audio generation jobs were observed in the RQ worker logs.

| RQ job identifier | Execution time | Result |
|---|---:|---|
| c3f38520-9c18-4146-a04b-0b5eaa651f8d | 22.903757 s | Job OK |
| deba74b2-eb17-4801-b919-4fad19119773 | 6.238659 s | Job OK |

The first recording had an observed browser playback duration of approximately 125 seconds.

Its approximate generation speed was 5.46 times realtime.

These are individual development smoke-test results, not generalized performance benchmarks.

## Manual browser verification

The following scenarios were successfully verified during implementation:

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

Reproduction procedures are provided in [week-04-audio-and-concept-maps.md](week-04-audio-and-concept-maps.md).

## Independent PR verification

The original independent PR #80 review reported:

- Frontend: 60/60 tests passed.
- Piper synthesis: 16/16 tests passed.
- Audio backend: 53/53 tests passed.
- Concept map backend: 110/110 tests passed.
- Total: 239 unique automated tests passed.
- GitHub CI: 16/16 checks passed.
- TypeScript, ESLint and production build passed.
- PostgreSQL migrations passed.
- Production dependency audit: zero vulnerabilities.

These results represent the reviewed revision at the time of the independent assessment. They do not establish CI status for subsequent commits.

## Saved-recording persistence verification

Verified: December 26, 2026.

A completed recording was successfully retrieved through both paper-scoped and individual audio APIs.

| Scenario | Observed result |
|---|---|
| Paper-scoped recording listing | PASS |
| Individual recording retrieval | PASS |
| RQ job status | Finished |
| Browser refresh persistence | PASS |
| Recording available after reopening the paper | PASS |
| Browser playback after refresh | PASS |
| Media type | audio/mpeg |
| Encoded size | 705,767 bytes |
| Transcript segments | 3 |

Paper ID:

```text
020f75a6-b5eb-48e7-8504-d4e73012c9f7
```

Audio ID:

```text
4b97519b-8209-4df2-87dc-f30819cce38c
```

These observations confirm that completed recordings and their transcript metadata remain available after refreshing the browser.

## Audio generation progress and loading verification

Verified: December 26, 2026.

During initial browser verification, audio generation progress remained at 0% until completion.

The worker heartbeat configuration was updated to persist progress more frequently while maintaining the existing job lease mechanism.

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

## Browser failure and retry verification

Verified: December 28, 2026.

A controlled runtime failure was introduced to verify the complete browser error-handling and manual recovery workflow using the real Piper/FFmpeg worker.

### Controlled failure procedure

A temporary Docker Compose override was created outside the repository with the following worker configuration:

```yaml
services:
  worker:
    environment:
      PIPER_MODEL_PATH: "/audio/voices/nonexistent-test-model.onnx"

  postgres:
    ports: !reset []
```

The PostgreSQL port override was required because the Windows host rejected binding port 5432. PostgreSQL remained accessible through the internal Docker network.

The invalid model path was confirmed inside the running worker container.

A read-aloud request was then submitted through the browser, deliberately causing speech synthesis to fail.

### Recovery procedure

The worker was recreated using the original audio configuration:

```bash
docker compose -f compose.yaml -f compose.audio.yaml up -d --no-build --no-deps --force-recreate worker
```

This restored the valid Piper model configuration:

```text
/audio/voices/en_US-lessac-medium.onnx
```

The failed recording was retried through the existing browser retry interface.

### Observed results

| Scenario | Result |
|---|---|
| Controlled speech synthesis failure | PASS |
| Browser error message displayed | PASS |
| Retry generation control displayed | PASS |
| Valid Piper configuration restored | PASS |
| Manual retry through browser | PASS |
| Successful audio generation after retry | PASS |
| Audible playback after recovery | PASS |

**Overall result: PASS.**

The test confirms that a real synthesis failure is surfaced through the browser and that the failed recording can be successfully retried after restoring the speech engine configuration.

The failure configuration was temporary and stored outside the Git repository. No voice models or database records were deleted or manually modified. Recovery required worker recreation only, without rebuilding the Docker images.

## Post-integration automated verification

After integrating upstream audio and podcast changes, the following automated verification results were obtained:

| Verification | Result |
|---|---|
| Backend audio job, persistence and podcast generation tests | 92 passed |
| Frontend automated tests | 60 passed |
| TypeScript validation | PASS |
| ESLint validation | PASS |
| Production frontend build | PASS |

These results are separate from the original independent review's 239 unique automated tests and should not be added to that total.

Automated backend coverage includes:

- Temporary synthesis failure handling.
- Automatic retry.
- Manual retry.
- Permanent synthesis errors.
- Invalid transcript handling.
- Audio persistence.
- Podcast generation contracts.

Browser failure handling and manual retry were subsequently verified against the real Piper/FFmpeg worker on December 28, 2026.

The automated results above reflect the tested integration revision and are not presented as a new full-suite run against every subsequent documentation commit.

## Podcast compatibility and known limitations

The upstream podcast script-generation implementation was integrated from main, and its automated contract tests passed.

The upstream implementation supports:

- Two-host podcast scripts.
- Interview podcast scripts.
- Lecture podcast scripts.
- Grounded transcript evidence.
- Model configuration and generation metadata.

The existing audio persistence and worker contracts recognize podcast records and support evidence validation.

However, the current real Piper adapter supports read-aloud synthesis only. It does not synthesize generated podcast scripts.

The current frontend audio creation interface also remains limited to read-aloud requests.

Podcast script-generation compatibility and real podcast speech synthesis are distinct capabilities. Successful automated contract tests do not establish end-to-end real podcast audio generation.

Full podcast speech integration would require connecting the generated script to the audio synthesis pipeline while preserving source positions, validated evidence and transcript timestamps.

Distinct speaker voices would additionally require appropriate voice configuration.

This limitation is explicitly documented and remains subject to reviewer acceptance or additional implementation within the agreed issue scope.

## Final branch verification

Verified: December 28, 2026.

At the time of branch ancestry verification:

- Remote branch commit: `28a6ccf`.
- Latest fetched main commit: `a07ca23`.
- Commits behind main: 0.
- Branch-wide whitespace validation: passed.
- Original trailing whitespace issue: corrected in commit `1d6df8a`.

Validation command:

```bash
git diff --check origin/main...origin/feat/issue-20-audio-and-concept-maps
```

The command completed without reporting whitespace errors.

The recorded commit identifiers describe the branch state at the time of verification. Subsequent documentation commits may advance the branch HEAD.

## Runtime verification summary

| Requirement | Status |
|---|---|
| Real Piper speech synthesis | PASS |
| FFmpeg MP3 encoding | PASS |
| Frontend/backend read-aloud integration | PASS |
| Entire-paper read-aloud | PASS |
| Selected-text read-aloud | PASS |
| Section read-aloud | PASS |
| Browser playback controls | PASS |
| Transcript synchronization | PASS |
| Audio persistence | PASS |
| Generation loading state | PASS |
| Intermediate progress reporting | PASS |
| Browser failure handling | PASS |
| Manual retry and recovery | PASS |
| Playback following recovery | PASS |
| React Flow rendering and interaction | PASS |
| Automated podcast contract compatibility | PASS |
| Real podcast speech synthesis | Not implemented |

## Remaining verification and approval

The following items remain outstanding:

- Reviewer acceptance of the documented podcast synthesis limitation, or additional implementation if required within Issue #20.
- GitHub CI verification following the final documentation updates.
- Final reviewer approval.

All documented read-aloud runtime verification scenarios have been completed successfully, including real Piper synthesis, FFmpeg encoding, browser playback, transcript synchronization, recording persistence, generation progress, controlled failure handling and manual recovery.

React Flow rendering and interaction have also been verified successfully.

The remaining podcast synthesis limitation is explicitly distinguished from the completed read-aloud implementation and automated podcast contract verification.

## Final post-merge integration verification

Verified: December 28, 2026.

- Latest integrated main commit: `246e124`.
- Integration merge commit: `53eb8d3`.
- Commits behind main at verification: 0.
- All three reviewer-requested Ruff import errors corrected.
- Remaining Markdown trailing whitespace corrected.
- Git whitespace validation passed.
- Fresh PostgreSQL database migrations passed.
- Targeted integration tests: 139 passed in 51.13 seconds.
- Failed tests: 0.

The test suite covered audio jobs, audio persistence,
Piper synthesis, audio recovery, automatic recovery,
monitoring, readiness and podcast generation contracts.

Tests were executed using isolated PostgreSQL and Redis
containers with the latest merged application source.

The existing Docker worker image was reused, with the
new Prometheus dependency installed in a disposable
test container. The application database and saved
recordings were not modified by these tests.

Final GitHub CI verification remains pending.
