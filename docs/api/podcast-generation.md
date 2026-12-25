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

`PODCAST_TEMPERATURE` controls podcast generation temperature (default `0.2`, valid range `0`–`2`). `OLLAMA_NUM_CTX`, `OLLAMA_URL`, `OLLAMA_MODEL`, and `OLLAMA_TIMEOUT` continue to configure the shared Ollama client. Existing non-podcast features retain their default temperature of `0` unless `OLLAMA_TEMPERATURE` is set.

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
