# Collection and audio follow-up — Weeks 3–4 (#15, #20)

## Scope

The original collection manager, live extraction progress, editable comparison,
evidence navigation, Excel export, read-aloud controls and React Flow concept
maps remain in place. This follow-up fills the missing collection import and
CSV paths and connects the existing grounded podcast-script endpoint to the
durable audio workflow. No new database migration, AI model, or voice weights
are needed to implement or run the offline tests.

### Week 3 — collection workflow

- CSV and Excel export use the same current comparison rows and the existing
  spreadsheet-formula protection. CSV is UTF-8 with BOM, CRLF and escaped fields.
- Choose a folder containing PDFs (including nested directories). Empty,
  non-PDF and over-25-MiB files are excluded. Eligible PDFs are uploaded one
  at a time through the existing validated upload path, with per-folder
  progress, duplicate handling and failure counts. Other files continue if
  one fails.
- DOI and arXiv identifiers support metadata lookup and import; public HTTPS
  PDF URLs support access checks and import. The backend remains responsible
  for safe retrieval and rejects unsupported or inaccessible sources.
- Imported/stored papers and known duplicates are attached to the selected
  collection. No batch-extraction API or extraction limits are changed.
- Folder upload is browser-driven, not a new persistent background import
  job. Closing the page can interrupt uploads; already attached papers stay
  saved. The browser needs directory-picker support.

### Week 4 — podcast playback and provenance

1. Open a stored paper and choose **Podcast** in the audio panel.
2. Select **Two hosts**, **Interview**, or **Lecture**, and a requested
   duration. Generate the grounded script and inspect the turns and evidence.
3. Select **Generate audio**. The API validates the saved paper, source
   passage IDs, page ranges, exact source quotes and speaker roles against
   the script. Source text is not substituted for the podcast.
4. The existing audio job pipeline synthesizes the actual script turns,
   preserves transcript timings and per-turn evidence, and stores audio
   using the existing data model. Retry and request-key semantics remain.
5. Reopen a recording, play, pause, seek and change playback speed; examine
   its source-linked transcript. Existing selected-text/section/whole-paper
   read-aloud and concept-map interactions remain available.

The optional Piper worker uses the already-configured voice for all turns,
with spoken host/guest labels for dialogue modes. Distinct voices per speaker
are not implemented. The default fake synthesizer creates silent test audio;
the player explicitly labels this. Real audible podcast generation requires
a working existing Ollama service/model (or the endpoint's supported fallback)
and an already-configured Piper voice and FFmpeg. The script evidence checks
are structural and quote-based, not proof of semantic entailment or server
authentication of a client-submitted script.

## Automated checks

From the frontend directory, run:

```sh
npm ci
npm run lint
npx tsc --noEmit
npm test
npm run build
```

From the API directory, with an **isolated test PostgreSQL database** migrated
to head and the existing API dependencies installed:

```sh
python -m pytest tests/test_podcast_audio_integration.py tests/test_audio_persistence.py tests/test_audio_jobs.py tests/test_audio_synth.py tests/test_audio_source.py -v -rs
```

The new tests exercise all three modes, saved script versus source text,
idempotency, invalid evidence, API-to-audio persistence, worker completion,
HTTP range playback and mock Piper timing. The FFmpeg-specific test runs
when FFmpeg and FFprobe are installed; it encodes synthetic PCM, not real
model-generated speech. Existing script-generator tests are under
`tests/unit/test_podcast_generation.py` at the repository root. No external
documents, language-model calls or new voice weights are needed for these
automated tests.

## Manual acceptance (not replaced by automated tests)

Use synthetic or authorized test PDFs. Never delete the existing database
volume to run verification.

| Check | Expected result |
|---|---|
| Create collection, attach individual PDF and nested PDF folder | Files appear in the intended collection; non-PDFs and failed uploads are reported |
| Import a known accessible DOI/arXiv or HTTPS PDF; retry a duplicate | The stored paper is attached once; inaccessible inputs show an error |
| Run a small existing batch, edit a value and open evidence | Progress updates; edit persists; correct page opens |
| Download CSV and Excel | Same comparison results; quotes/newlines and formula-leading cells are safe |
| Generate each podcast script with the existing configured model | Mode, role turns, evidence and fallback warning (if applicable) are visible |
| Generate audio with the existing Piper/FFmpeg setup | Audible spoken script, timeline, controls and evidence; not the original paper read verbatim |
| Reload workspace and reopen saved podcast | Recording/transcript can be played again |
| Select PDF text and read aloud; interact with concept map | Previous workflow remains functional |

The actual configured browser, remote imports, Ollama and Piper voice should
be verified by a team member who already has the models before claiming
full live acceptance. See the historical Week 3/4 verification documents for
the original implementation evidence.

## Final integration verification

After merging Wesal's final ingestion hardening (#90):

- Workspace and collection remote imports share the same lookup,
  access-check and import helpers.
- DOI and arXiv identifier handling is consistent across both interfaces.
- Workspace folder monitoring and collection-specific PDF attachment
  remain separate workflows because they serve different purposes.

Local verification:

- Frontend automated tests: 71 passed.
- Podcast integration tests: 19 passed, including FFmpeg MP3 encoding.
- Backend regression tests: 90 passed.
- ESLint, TypeScript and production build passed.
- PostgreSQL 17 migrations completed successfully.
- Temporary test database removed after verification.

No new AI models or voice weights were downloaded. Live browser acceptance,
external paper retrieval and real model-generated podcast playback remain
to be verified.
