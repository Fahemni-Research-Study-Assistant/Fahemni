# Grounded podcast-script generation

## Endpoint

`POST /papers/{paper_id}/podcast-script`

The endpoint generates a structured script from the stored passages of exactly one paper. It does not synthesize audio; Piper/FFmpeg audio rendering and durable audio-job handling remain separate integration responsibilities.

### Request

```json
{
  "mode": "two_host",
  "focus": "Explain the method and the main limitations",
  "duration_minutes": 5
}
```

`mode` is one of:

- `two_host`: two alternating presenters (`host_a`, `host_b`).
- `interview`: host and guest roles (`host`, `guest`); the guest is a fictional explanatory role, not a claim that a paper author was interviewed.
- `lecture`: one presenter (`narrator`).

`focus` is optional and limited to 500 characters. `duration_minutes` defaults to 5 and is limited to 3–15.

### Response contract

The response contains `schema_version`, `paper_id`, `mode`, `title`, `segments`, `transcript`, `sources`, `warnings`, and `generation`.

Each segment contains a `speaker_role`, spoken `text`, `source_positions`, and `evidence`. Each evidence item contains the paper and passage identifiers, page, source identifier, canonical quote, and `source_position`. `sources` is the ordered list addressed by those positions; offsets cover the stored page text and can be used with the existing `/papers/{paper_id}/audio-records` contract. `transcript` is the newline-joined spoken segment text, without the speaker labels.

## Evidence validation

The server selects complete source sentences in reading order before generation. Each block supplies at most four quotes. Both turns in a block reference that evidence. The model can supply only the opening and explanation. Extra fields, including invented citations or roles, invalidate the reply. The server verifies the canonical wording against the selected passage and assigns the speaker and source positions. A paper without usable prose or a script that cannot be grounded returns HTTP 502.

When a podcast is completed through `POST /audio-records/{audio_id}/complete`, every transcript segment must carry at least one `evidence` item with a `source_position` and quote. The quote is checked against the immutable source snapshot at that position. A missing quote, unrelated source position, or unsupported quote rejects completion with HTTP 422. Read-aloud records retain their exact-input transcript rule and do not require quote evidence.

This validates quote identity and source linkage. It does not independently prove that every paraphrased sentence is semantically entailed by the quotation; representative human grounding review remains necessary.

## Model settings and reproducibility

The `generation` object records provider, model ID, temperature, context size, prompt version, prompt SHA-256, input SHA-256, requested duration, passage/context counts, prompt character count, and generation latency. A structured `podcast_script_generated` log event records the same non-content metadata. Raw paper text and prompts are not written to logs.

`PODCAST_NUM_CTX` (default `4096`) sets the context of podcast calls; prompts are short, and a small context keeps qwen2.5:3b fully on a 4 GB GPU. `PODCAST_TEMPERATURE` controls podcast generation temperature (default `0.2`, valid range `0`–`2`). `OLLAMA_URL`, `OLLAMA_MODEL`, and `OLLAMA_TIMEOUT` continue to configure the shared Ollama client. Existing non-podcast features retain their default temperature of `0` unless `OLLAMA_TEMPERATURE` is set.

## Known limitations

- Generation is synchronous and may take several seconds on local hardware.
- The script uses only passages that fit the configured context; response warnings identify truncation or skipped passages.
- Evidence checks verify quote-to-source integrity, not semantic entailment.
- The API returns a script and source map; audio synthesis and browser playback are separate services/components.

### Version 5

Each section has two spoken turns. The server alternates statements in two-host mode, pairs a host question with a guest answer in interviews, and keeps the same narrator throughout a lecture. A request can use up to 15 sections and two attempts per section. The existing generation_attempts field reports the maximum attempts used for any section. The prompt digest covers the system instruction and the ordered user prompts, including retries. Passage counts describe distinct passages selected for model calls. Whole sentences are selected, so passages_truncated is zero.

The budget uses 150 spoken words per minute and adjusts for earlier turns. A three-minute script has a target of 450 and an inclusive range of 337 to 562. The working goal is capped at twice the selected evidence word count. Short papers can produce shorter scripts with a warning. The upper limit and, when the working goal supports it, the lower limit are enforced on generated text. The server reserves space for numerical sentences, supplies qualitative context to the model and reads the selected quantitative statements verbatim. Numeric rewriting is rejected. Number-word detection and comparison checks are heuristic.

Warnings include section, attempt and reason. A failed section gets one corrective prompt. If both attempts fail, the complete draft is discarded and generation_strategy is extractive_fallback. This uses ordered source prose with mode-specific framing and may miss the duration target. A response with HTTP 200 can therefore still fail generation acceptance. Review the strategy, warnings, transcript, word count and evidence together.

For audio completion, project each segment to text, source_positions and evidence. Each evidence item in the completion payload contains only source_position and quote. Keep the script's source ordering intact.

### V6 review corrections

Each system-plus-user prompt, including retries, is checked against the calculated character budget before dispatch. Oversized sections use extractive fallback without truncating evidence. Zero dispatched calls are represented by zero passages sent and zero generation attempts. This is a conservative character estimate, not exact tokenizer accounting. The polarity guard rejects common opposing result directions and explicit negation when matching source terminology; it is not a general entailment model.

Run `python ai-models/inference/evaluate_week4_podcast.py` against a running Ollama instance. The JSON report retains full transcripts, evidence counts, estimated duration, strategy, warnings and model metadata. Review each transcript against the PDF for factual accuracy, coherence and mode suitability before recording human quality judgments.

### Observed V6 live evaluation

The three-minute evaluation on `sample_concept_paper.pdf` using `qwen2.5:3b` (4096 context, temperature 0.2) returned all three modes with 78/78 valid evidence occurrences and all three estimated durations within tolerance. All three returned `extractive_fallback`; no complete LLM-written script was accepted. A successful response or evaluator exit code does not imply LLM acceptance. See the [Week 4 review report](../weekly-reports/week-04-rana.md#pr-81-review-follow-up-v6) for per-mode metrics, rejection reasons and quality limitations.

### Version 7: conversation instead of reading aloud

Version 7 replaces the rules of versions 5 and 6 where they differ.

| Before | Now |
|---|---|
| One failed section discarded the whole script | Only that section reads the paper's own words (`generation_strategy: "mixed"`) |
| One bad sentence rejected its section | The sentence is dropped; up to three attempts when nothing is left |
| "Stay close to the wording", statements only | Explain in simple words; Host A asks, reacts or introduces, Host B explains |
| Four unrelated sentences per section | Four neighbouring sentences, so a section has one topic; references are skipped |
| All numerical sentences were read out | At most one key figure per section is quoted; other numbers need the same source sentence, unit and subject |

- `extractive_fallback` is returned only when no usable script could be written or Ollama is unavailable.
- `generation.copied_share` is the share of spoken words inside runs of eight or more words copied from the evidence. A section that mostly copies is asked once to explain instead.
- Each explanation sentence gets a short second model call that drops it when it contradicts the evidence. On 17 hand-written claims this caught 7 of 8 wrong ones and rejected 2 of 9 correct ones. It still misses some swapped details, so listeners should check the quotations.
- After 90 seconds, each remaining section gets one attempt.

## Questions while listening

`POST /audio-records/{audio_id}/ask` with `{"question": "What does that mean?", "position_ms": 42000}` returns `{"answered", "answer", "sources": [{"page_number", "quote"}]}`. The model sees the turn being played, its evidence and the best matching sentences of the paper. An answer without a valid source sentence, or with a number that is not in it, is replaced by "The paper does not say enough to answer that." Errors: 404 unknown recording, 409 not a podcast, 422 invalid question, 502 unusable reply, 503 database or Ollama unavailable. Questions are not stored.

## A podcast about one part of the paper

`GET /papers/{paper_id}/sections` lists the headings found in the stored text: `[{"title", "page_number", "heading_offset"}]`. Lines of code, tables, the end matter and parts under 40 words are left out. Pass one to `POST /papers/{paper_id}/audio-source` and send its `sources` (one range per page), with an optional `section` title, to `POST /papers/{paper_id}/podcast-script`. The script then uses only that text, and its audio record is saved with `source_kind` `section` or `selection`. Ranges that do not match the stored pages return 422. Headings come from text patterns, so some papers list few sections; highlighted PDF text works for those.
