# Extraction evaluation: precision, recall and F1

> Scores after the Week 6 fixes: `week6-extraction-concept-fixes.md`. The scores below are
> the earlier baseline.

Week 5, GitHub #23 (owner: Rama). Measures how well the batch extraction worker
(`batch-extraction.md`) finds the right values, by comparing its output with
hand-made answer keys. The interruption and duplicate checks of #23 are in
`batch-extraction.md`; the 20-50+ paper load test is separate work.

| File | Role |
|---|---|
| `app/extraction/evaluation.py` | Answer-key format and scoring (no model, no database) |
| `scripts/extraction_eval.py` | `run` (extract with Qwen, then score) and `score` (one saved extraction) |
| `tests/fixtures/extraction_eval/*.gold.json` | Answer keys |
| `tests/fixtures/make_extraction_eval_papers.py` | Generates the three new papers |
| `tests/test_extraction_evaluation.py` | Tests of the keys and the scoring |

## Papers

All are short original texts written for Fahemni, with invented results.

| Paper | Experiments | What makes it hard |
|---|---|---|
| `sample_experiment_paper.pdf` | 3 | Two models and two datasets, but only three of the four combinations |
| `sample_vision_paper.pdf` | 3 | Quotes a 95.0% result of **another** paper |
| `sample_speech_paper.pdf` | 2 | Never names an optimizer; contains percentages that are not accuracies |
| `sample_survey_paper.pdf` | 0 | Mentions methods and data, but evaluates nothing |
| `sample_concept_paper.pdf` | 0 | Explains gradient descent, but trains nothing |

The answer keys were written before the model was run on them for scoring, and were
not changed after seeing its answers. Every answer has a page and a quote, and a test
checks that the quote is in the PDF and contains the value. **The keys are drafts:** a
person must still check them and fill in `labelled_by`.

## Scoring

Only `reported` values count, one per field and experiment.

| Case | Counted as |
|---|---|
| Value equals the key (or an alias), in the same experiment | correct |
| Any other value, or a value for a field the paper does not report | wrong |
| Value in the key that was not reported correctly | missed |

- Precision = correct / (correct + wrong). Recall = correct / (correct + missed).
  F1 combines both. A wrong value in place of a right one lowers both.
- **The link matters.** Rows are paired with the key in the way that gives the most
  correct values; a right accuracy next to the wrong model is wrong.
- Case, punctuation, articles and the field's own name are ignored ("the Adam
  optimizer" = "Adam"). Numbers must be equal. For the task, extra words are allowed.
- `needs_review` is not a value: it counts as missed, and `flagged` shows how often the
  reviewer was warned. A row that matches no experiment cannot be flagged for one.
- Totals add up the values of all papers, so papers with more results weigh more.

## Recorded run

`qwen2.5:3b`, prompt `extraction-v3`, temperature 0, 25 December 2026. Two runs gave the
same scores. The first took about 2 minutes for the 5 papers.

| Field | Precision | Recall | F1 | Correct | Wrong | Missed |
|---|---|---|---|---|---|---|
| accuracy | 1.000 | 0.875 | 0.933 | 7 | 0 | 1 |
| model | 0.875 | 0.875 | 0.875 | 7 | 1 | 1 |
| task | 1.000 | 0.667 | 0.800 | 2 | 0 | 1 |
| dataset | 1.000 | 0.625 | 0.769 | 5 | 0 | 3 |
| optimizer | 0.000 | 0.000 | 0.000 | 0 | 1 | 2 |
| **All** | **0.913** | **0.724** | **0.808** | 21 | 2 | 8 |

- 5 of 8 experiments were complete and linked correctly.
- All 8 fields that a paper does not report were left empty: no invented values.
- The result quoted from another paper (95.0%) was not extracted.

What went wrong:

- **Right answer, wrong quote.** Qwen often gives a correct value with a quote that does
  not contain it. The builder refuses it and marks it `needs_review`: this safety rule
  costs recall. It explains the missed task and two missed datasets.
- **Optimizer.** Qwen answered "Adam optimizer with a learning rate of 0.001 and a batch
  size of 32". It holds the right name, but the prompt asks for the short value, so the
  strict comparison counts it as wrong. For the vision paper it skipped the field.
- **Wrong model.** In `sample_experiment_paper.pdf` the third result was given to
  logistic regression instead of TinyBERT. This is the most harmful error, because it is
  shown as `reported`.

## Run it

From `services/api` (`run` needs Ollama; neither command needs PostgreSQL or Redis):

```powershell
..\..\.venv\Scripts\python -m scripts.extraction_eval run --out report.json --save-extractions extractions
..\..\.venv\Scripts\python -m scripts.extraction_eval run --model qwen2.5:7b
..\..\.venv\Scripts\python -m scripts.extraction_eval score tests\fixtures\extraction_eval\sample_vision_paper.gold.json extractions\sample_vision_paper.extraction.json
..\..\.venv\Scripts\python -m pytest tests/test_extraction_evaluation.py -v
```

Score the model's own output, before a reviewer corrects it.

## Known limitations

- **Small development set:** 5 short synthetic papers and 29 values. One value changes
  recall by about 3 points, so this is a baseline for comparing prompts and models, not
  evidence of quality on real papers. The final evaluation (Week 7, #33) needs unseen
  real papers.
- **Not part of Salma's dataset yet.** `evaluation/manifests/v1.json` holds questions,
  not extraction answers. Adding these keys needs a new version agreed with Salma.
- **Five fields only** (task, model, dataset, accuracy, optimizer). Custom fields need
  their own keys.
- **Evidence is not scored.** The builder already checks that each quote is in the paper
  and contains the value, not that it is the best quote.
