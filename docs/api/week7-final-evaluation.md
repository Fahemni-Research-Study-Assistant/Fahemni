# Week 7: final evaluation of extraction, concept maps and a 50+ paper batch

GitHub #33 (owner: Rama).

**Status: measured on 29 December 2026** with `qwen2.5:3b` on an RTX A2000 (4 GB). Rama checked
the answer keys before any model read the papers. Nothing was changed after the scores.

## What is measured

| Question | How |
|---|---|
| How good is extraction on papers it has never seen? | 8 new invented papers: precision, recall, F1, and results linked to the right model and dataset |
| How good is extraction on real research papers? | 5 short papers from arXiv, scored apart from the invented ones |
| How good are concept maps on papers they have never seen? | 5 new papers: concepts, links, and the direction of the links |
| How many papers does a large batch really finish? | 60 generated papers through the real queue, with all workers killed once: attempted, successful, failed |

The project plan keeps these apart: quality comes from the small, checked set, and the large
batch only tests processing. The scores of the generated papers are not quality scores.

## Why the papers count as unseen

- The invented papers were written after the last change to the prompts and rules
  (`extraction-v6`, `concepts-v4`, `concept-links-v1`), on subjects that were not used before.
- The real papers were never used in this project, are not among the ten papers of the RAG
  evaluation (#32), and appeared after `qwen2.5:3b` was released (September 2024).
- The answer keys were written before any model read the papers.
- `evaluation/week7-final/lock.json` holds fingerprints of the papers, the keys, the code, the
  model settings and the model itself. `run` stops if anything differs.
- The first round is the result. A second round only shows whether the scores repeat, and `run`
  never overwrites a saved result.
- A paper that fails is counted: all its values are missed.

Nothing may be changed because of these scores. A later improvement needs new papers.

## The papers

| Extraction | What makes it difficult |
|---|---|
| X-ray images | Results in a table; the dataset is only in the caption |
| Handwriting | Three results in one sentence |
| Card fraud | Other percentages beside the accuracy; no optimizer |
| Teaching chatbots | An essay: there is nothing to extract |
| Weather | An error in degrees, not an accuracy |
| Birds | A better result of another group; "its accuracy" without the model's name |
| Languages | Three models on two datasets |
| Essay marking | The accuracy is 0.874; the 79% describes the teachers |

Concept maps: vaccines, prices and inflation, encryption, earthquakes, and music.
Together they have 38 required concepts and 35 required links.

### Real papers

| Paper | Pages | What makes it difficult |
|---|---|---|
| [Fake news](https://arxiv.org/abs/2411.10713v1) | 6 | Three versions of one model |
| [Acoustic scenes](https://arxiv.org/abs/2507.19557v1) | 4 | Two systems with the same small model; no optimizer |
| [Nepali signs](https://arxiv.org/abs/2510.11243v1) | 6 | Validation accuracies (98.99%, 96.70%) next to the reported ones |
| [Cat breeds](https://arxiv.org/abs/2602.07534v1) | 5 | A table with six results of other groups |
| [Galaxies](https://arxiv.org/abs/2606.08826v1) | 4 | "About 90%" in the text, exact fractions in a table |

All are CC BY 4.0. The PDFs are not in the repository; authors, addresses and fingerprints are
in `evaluation/week7-final/real-papers.json`. To repeat the measurement, save each one under its
name in `local-results/week7_papers`. They were chosen for their length, licence and a reported
accuracy, before a model read them. They are used for extraction only: judging a concept map of
a real paper needs somebody who knows its subject.

Rules for the keys, fixed before the run:

- Only the paper's own models count. Repeating a result of another group is a mistake.
- The accuracy is the one the authors give as their result. A training or validation accuracy
  next to it is a mistake.
- The Nepali paper calls 90.45% and 88.78% its classification accuracies, but its Table 1 lists
  them as training accuracies. The key follows the authors' text.

Generator of the invented papers, and all keys:
`services/api/tests/fixtures/make_week7_final_papers.py`.

## Run it

`rehearse` and `run` need PostgreSQL (`DATABASE_URL`, migrations applied) and Redis
(`REDIS_URL`). Use a separate test database. From `services/api`:

```powershell
# 1. Check the keys in the generator, change LABEL there, and write the files again
..\..\.venv\Scripts\python tests/fixtures/make_week7_final_papers.py
# 2. Lock (refused once there is a result)
..\..\.venv\Scripts\python -m scripts.final_evaluation lock
# 3. Try every step with a fake model: no Ollama, no GPU, about one minute
..\..\.venv\Scripts\python -m scripts.final_evaluation rehearse --out rehearsal.json
# 4. The real measurement, with qwen2.5:3b. Writes evaluation/week7-final/results.json
..\..\.venv\Scripts\python -m scripts.final_evaluation run
```

`verify` checks the lock without running anything. `--skip-batch` measures the quality only.
`run` ends with an error if a paper of the batch is lost or saved twice. Low scores are not an
error: they are the result.

Tests: `tests/test_final_evaluation.py` and `tests/recovery/test_final_evaluation_run.py`.

## The result file

| Part | Contents |
|---|---|
| `lock` | Fingerprints and settings that were used |
| `rounds` | Per round and kind: papers attempted and successful, scores, every wrong or missed value, the model's answers, seconds |
| `same_scores_in_every_round` | Whether the rounds agree |
| `batch` | In this measurement the printed summary only, see "The batch". Normally: `attempted`, `successful`, `failed`, `not_accounted_for`, the target of 50, and the full load-test report |

One blank page is added to the batch on purpose, to show that an unreadable paper fails alone.
So 60 attempted papers can give at most 59 successful ones.

## Results

Round 1 is the result. All 18 papers were processed; none failed.

| | Precision | Recall | F1 | Correct / wrong / missed |
|---|---|---|---|---|
| Extraction, 8 invented papers | 0.977 | 0.677 | **0.800** | 42 / 1 / 20 |
| Extraction, 5 real papers | 0.833 | 0.588 | **0.690** | 20 / 4 / 14 |
| Concepts, 5 invented papers | 1.000 | 0.921 | **0.959** | |
| Links between concepts | 0.893 | 0.571 | **0.697** | 20 of 35 required links found |

Precision: how much of what is shown is right. Recall: how much of what should be there is found.

| Extraction by field (F1) | Invented | Real |
|---|---|---|
| Task | 1.000 | 1.000 |
| Optimizer | 1.000 | 0.857 |
| Dataset | 0.692 | 0.750 |
| Model | 0.786 | 0.400 |
| Accuracy | 0.720 | 0.667 |
| Results complete (model, dataset and accuracy together) | 9 of 16 | 2 of 10 |
| Not reported, and left empty | 6 of 6 | 1 of 1 |

### What went wrong

- **Mostly missing, rarely wrong.** The invented papers have one wrong value: three datasets
  written as one. The four wrong values of the real papers are one correct result (GCViT-Tiny,
  92.00%) listed three times.
- **No result of another group was reported as the paper's own**, in either set.
- **Several results in one paper** are the main weakness: handwriting has 0 of 3 complete,
  languages 3 of 6 (the whole second dataset is missing), birds 1 of 2.
- **Quotes that do not name the value.** On real papers the model often gives a value with a
  sentence that does not contain it ("The optimized model ..." for "Optimized Deep Learning
  Model"). The value is then withheld and marked for review: 6 of the 14 missed values.
- **Nepali signs:** both results were withheld, because no quote for them was found in the paper.
- **Maps:** no invented concept and no invented link. Every link error is a wrong direction
  (3), and 15 required links are missing. The rules alone cost up to 5 of these (see below).

### Does it repeat?

Not completely, although the temperature is 0. In round 2 the 8 invented extraction papers gave
exactly the same values. Two real papers and one map differed:

| F1 | Round 1 (result) | Round 2 |
|---|---|---|
| Extraction, invented | 0.800 | 0.800 |
| Extraction, real | 0.690 | 0.733 |
| Links | 0.697 | 0.719 |

### The batch

**60 papers attempted, 59 successful, 1 failed** (the blank page that was added on purpose). The
target of 50 is met. No paper was lost or saved twice.

| | First run | Repeat |
|---|---|---|
| Attempted / successful / failed | 60 / 59 / 1 | 60 / 59 / 1 |
| Time | 561.6 s (6.4 papers a minute) | 563.7 s (6.4 papers a minute) |
| One paper, median and longest | 9.2 s, 11.3 s | 9.4 s, 11.6 s |
| Worker killed with a paper in progress | 1 | 1 |
| That paper was done, without anybody pressing run | 373 s after the crash | 370 s after the crash |

The batch was run twice. The first one processed all papers, but its temporary folder was gone
when the detailed report had to be saved, for a reason we could not find. `results.json` therefore
holds an `error` with the printed summary in `batch`, and `run` ended with an error. Only the
batch was repeated, with the same code and settings; its report is in
`evaluation/week7-final/batch-repeat.json`. The quality scores above were already saved and were
not measured again.

## Known limitations

- **The link rules cost correct links.** In the rehearsal every answer of the "model" is right,
  and still only 30 of the 35 required links are found (recall 0.857, precision 0.968).
  `app/concepts/links.py` drops four links that the paper states in two sentences or with
  another word ("it can be started by an earthquake"), and it turns one around: it reads "an
  antigen is a part of a pathogen" as "the antigen is needed for the pathogen". This was found
  before any model read the papers. It was not fixed, because the papers would then no longer
  be unseen. No model can score higher than this with the present rules.
- **Mostly short and synthetic.** 13 papers are invented and have 2 to 6 pages. The real ones
  have 4 to 6 pages; longer papers may not fit into the model's context.
- **Real papers were selected.** They are about classification and report an accuracy, which
  suits the requested fields. They do not stand for all research papers.
- **Same author.** The prompts, the papers and the keys were prepared by the same workstream,
  with the known weak points in mind. An independent author would be a stronger test.
- **Small.** 8, 5 and 5 papers: one mistake moves a score visibly, and so does the small
  difference between two rounds.
- **A crash can cost up to about 6 minutes.** If a worker is killed in the moment between taking a
  paper from the queue and recording it, recovery waits 5.5 minutes before it resumes that
  paper, so that normal retries are not disturbed. The paper is not lost.
- **The batch papers follow one pattern.** They test the queue, recovery and speed, not reading.
