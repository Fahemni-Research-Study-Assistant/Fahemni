# Week 7: final evaluation of extraction, concept maps and a 50+ paper batch

GitHub #33 (owner: Rama).

**Status: prepared, checked and locked; not measured yet.** Rama checked the answer keys on
29 December 2026, before any model read the papers. The measurement still needs the GPU. The
numbers of the rehearsal are not scores.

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
| `batch` | `attempted`, `successful`, `failed`, `not_accounted_for`, the target of 50, and the full load-test report |

One blank page is added to the batch on purpose, to show that an unreadable paper fails alone.
So 60 attempted papers can give at most 59 successful ones.

## Results

Not measured yet.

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
- **Small.** 8, 5 and 5 papers: one mistake moves a score visibly.
- **A crash can cost up to about 6 minutes.** If a worker is killed in the moment between taking a
  paper from the queue and recording it, recovery waits 5.5 minutes before it resumes that
  paper, so that normal retries are not disturbed. The paper is not lost.
- **The batch papers follow one pattern.** They test the queue, recovery and speed, not reading.
