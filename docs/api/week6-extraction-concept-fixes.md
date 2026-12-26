# Week 6: extraction and concept-map fixes

GitHub #28 (owner: Rama), first task. Fixes the weak points measured in
`extraction-evaluation.md` and `concept-map-evaluation.md`. The second task, automatic
recovery and the performance run, is in `batch-extraction.md` and `batch-load-test.md`.
The third task, the acceptance check, is in `week6-acceptance.md`.

## Results

`qwen2.5:3b`, temperature 0, 26 December 2026. Before: `extraction-v3` and `concepts-v3`.
After: `extraction-v6`, `concepts-v4` and `concept-links-v1`. The extraction
scores were the same in every run; the concept scores vary a little (see the next section).

**Tuning papers** are the ones from Weeks 4 and 5. **Check papers** (2 per feature) were
written before the fixes, to see whether a fix also helps on other papers.

| Extraction | Precision | Recall | F1 | Complete, linked results |
|---|---|---|---|---|
| Tuning papers, before | 0.913 | 0.724 | 0.808 | 5 of 8 |
| Tuning papers, after | 1.000 | 0.897 | **0.945** | 7 of 8 |
| Check papers, before | 1.000 | 0.455 | 0.625 | 0 of 7 |
| Check papers, after | 1.000 | 1.000 | **1.000** | 7 of 7 |

| Concept map | Concept F1 | Required links found | Overall link precision | Overall link F1 |
|---|---|---|---|---|
| Tuning papers, before | 0.723 | 3 of 25 | 0.800 | 0.209 |
| Tuning papers, after | 0.792 | 12 of 25 | 0.600 | **0.533** |
| Check papers, before | 0.929 | 2 of 16 | 1.000 | 0.222 |
| Check papers, after | 1.000 | 13 of 16 | 0.938 | **0.870** |

## Change to the frozen prompt: `concepts-v4`

`app/concepts/prompt.py` is in Rana's Week 6 freeze (#27). It was changed after the freeze
with Rana's agreement. In `evaluation/week6-rag/freeze.json` only the fingerprint of this
file was updated; every other frozen file and setting is unchanged.

| | Before | After |
|---|---|---|
| Prompt | `concepts-v3` | `concepts-v4`, with the second question `concept-links-v1` |
| SHA-256 | `d4eb03db4937...` | `f43520a6e6e3...` |
| Required links found, tuning papers | 3 of 25 | 12 of 25 |
| Required links found, check papers | 2 of 16 | 13 of 16 |
| Overall link precision, tuning papers | 0.800 | **0.600** (0.600 to 0.696 between runs) |
| Overall link precision, check papers | 1.000 | 0.938 (0.938 to 1.000 between runs) |

**The trade-off: link precision fell from 0.80 to about 0.60 on the tuning papers.** Before,
8 of 10 links were right. In the lowest run after the change, 15 of 25 are right, 8 are wrong
and 2 are the wrong way round. So the map gains 7 right links and 8 bad ones. The change was
accepted because the map now shows 12 of the 25 links that a student needs instead of 3, and
overall link F1 rose from 0.209 to 0.533. Links should be read as suggestions.

The "after" scores in the tables were measured first. With the frozen settings and
the same prompt, two later runs gave concept F1 0.840, link precision 0.696 and link F1
0.568 on the tuning papers, and 1.000, 1.000 and 0.896 on the check papers. One other run
gave 0.766, 0.636 and 0.520 on the tuning papers. The cause of these differences was not
investigated.

The freeze does not cover `app/concepts/builder.py` and `app/concepts/links.py`, which
also affect the links and also changed in this work.

## Change outside the freeze: `extraction-v6`

`app/extraction/prompt.py` is not in the freeze inventory, so no fingerprint belongs to it.

| | `extraction-v3` (before) | `extraction-v5` | `extraction-v6` (now) |
|---|---|---|---|
| F1, tuning papers | 0.808 | 0.945 | 0.945 |
| F1, check papers | 0.625 | 0.872 | 1.000 |
| Precision, tuning and check papers | 0.913, 1.000 | 1.000, 1.000 | 1.000, 1.000 |
| Recall, generated load-test papers | 0.954 to 0.98 | 0.875 | 0.914 |

The trade-off: recall on the very simple load-test papers is lower than with
`extraction-v3`, because Qwen still misses the optimizer in some of them.

## What changed in extraction

| Problem | Fix |
|---|---|
| Right value, wrong quote | The sentence that states the value is used, but only if the paper leaves no doubt (`_repair_quotes`): a number stated in exactly one sentence, a name found in the result quote of the same row, or a paper-level value found word for word |
| Result shown with the wrong model | If the result's sentence names another row's model or dataset, the name becomes `needs_review` (`_flag_wrong_links`). It is never corrected by guessing |
| "Adam optimizer with a learning rate of..." | The prompt asks for the name or number only |
| Results in the text, but answered "not reported" | The model now writes the experiment rows before the paper part. In the old order it first wrote "accuracy: not reported" and repeated that in every row |
| Optimizer missed in generated load-test papers (v5) | The example reply contained "optimizer: not_reported" and Qwen copied it. The example now has no "not reported" answer (v6) |
| Whole result left out without a sign | A warning shows the page and sentence (`_warn_missed_results`). It may be another paper's result, so nothing is added |

## What changed in the concept map

| Problem | Fix |
|---|---|
| Few links | A second, short question asks what each concept needs (1 to 2 seconds per paper). If it fails, the first reply's links are kept with a warning |
| Links the paper never makes | Dropped if no sentence names both concepts (`app/concepts/links.py`) |
| Links the wrong way round | Turned around if the paper explains the first concept with the second and never the opposite, with a warning |
| Missing concepts | The prompt asks for every idea that the paper defines, explains or names in a heading |

## Run it

From `services/api` (`run` needs Ollama):

```powershell
..\..\.venv\Scripts\python -m scripts.extraction_eval run --set dev
..\..\.venv\Scripts\python -m scripts.extraction_eval run --set check
..\..\.venv\Scripts\python -m scripts.concept_eval run --set dev
..\..\.venv\Scripts\python -m scripts.concept_eval run --set check
..\..\.venv\Scripts\python -m pytest tests/test_extraction_week6_fixes.py tests/test_concept_links.py -v
```

`tests/fixtures/make_week6_check_papers.py` generates the check papers and their keys.

## Known limitations

- **The check papers are no longer unseen.** Their first result showed the "not reported"
  problem, and the order of the reply was changed because of it. The rules for links and
  the example in `extraction-v6` were also chosen with their help, so 1.000 is too
  optimistic. With `extraction-v5` they scored 0.872. The final evaluation (#33) needs new papers.
- **Small and synthetic.** 9 short papers in total. The answer keys are drafts and still
  need to be checked by a person.
- **More links also means more wrong links** on the tuning papers: overall link precision
  fell from 0.80 to about 0.60. The machine-learning paper is the weakest (2 of 9 links right).
- **Qwen 3B still leaves out a result row** (1 of 15), and it still answers "not reported"
  for the optimizer in some papers (see `batch-load-test.md`).
- **Small prompt changes have large effects.** Other versions of the example scored
  between 0.53 and 0.87 on the check papers. Measure again after every prompt change.
- **The missed-result warning** only covers results that are named in
  their sentence, for example "accuracy".
- **Two results in one sentence** cannot be checked for a swapped model, because the
  sentence names both.
- **Existing saved results are not changed.** An unfinished batch job with a checkpoint
  from the old prompt asks the model again.
