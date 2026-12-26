# Week 6: acceptance check

GitHub #28 (owner: Rama), third task. One command says whether extraction, concept maps
and batch recovery work together: `services/api/scripts/acceptance_check.py`.

## Run it

PostgreSQL (with migrations) and Redis are needed; the full check also needs Ollama. Use a
separate test database. From `services/api`:

```powershell
$env:DATABASE_URL = "postgresql+psycopg://USER:PASSWORD@127.0.0.1:5432/fahemni_test"
$env:REDIS_URL = "redis://127.0.0.1:6379/0"
..\..\.venv\Scripts\python -m scripts.acceptance_check --quick
..\..\.venv\Scripts\python -m scripts.acceptance_check --out accepted.json
```

| Mode | Model | Time | Checks |
|---|---|---|---|
| `--quick` | Fake | about 1 minute | 7 |
| full | Qwen | about 4 to 5 minutes | 12 |

It prints PASS or FAIL per check. The exit code is 0 only if every check passed. A check
that cannot run counts as failed. The command deletes the records it created.

## Result

Full check, 26 December 2026, `qwen2.5:3b`, `extraction-v6`, `concepts-v4`:
**12 of 12 passed in 258 s.**

| Check | Passes if | Result |
|---|---|---|
| Services are ready | Migrations are up to date; Redis and the model answer | Pass |
| Uploaded papers go through a batch | All 3 readable papers finish | 3 of 3 |
| An unreadable paper fails alone | The blank page fails with a reason | Pass |
| Pressing `run` again repeats nothing | Nothing is queued; one result per paper | Pass |
| Every saved value has a quote | The quote is on the page that it names | 22 values |
| Saved values are right | Precision 1.0, recall at least 0.85 (1.0 in quick mode) | 1.0, 0.917 |
| A concept map is made from an uploaded paper * | At least 2 concepts and 1 link | 4 and 3 |
| Batch continues after all workers are killed | 19 of 20 papers finish with right values, and nobody presses `run` | Pass, 2 interrupted |
| Extraction scores, tuning papers * | Precision 0.95, recall 0.85, F1 0.90 | 1.0, 0.897, 0.945 |
| Extraction scores, check papers * | Precision 0.95, recall 0.80, F1 0.85 | 1.0, 1.0, 1.0 |
| Concept scores, tuning papers * | Concept F1 0.75, link precision 0.55, link F1 0.48 | 0.766, 0.636, 0.52 |
| Concept scores, check papers * | Concept F1 0.90, link precision 0.85, link F1 0.80 | 1.0, 0.944, 0.873 |

\* Full mode only. The killed-workers check always uses the fake model; the same test with
Qwen is in `batch-load-test.md`.

The limits are in `app/extraction/acceptance.py`. Tests: `tests/test_acceptance_rules.py`
(each rule also fails when it should) and `tests/recovery/test_acceptance_check.py` (the
command accepts a working system and rejects one without Redis).

The link check was improved after this run (review of the pull request). The concept scores
are now 0.840, 0.783 and 0.625 on the tuning papers and 1.0, 1.0 and 0.896 on the check papers.

## Definition of done of #28

| Item | Where |
|---|---|
| Reproducible command | This page |
| Automated tests | The two files above, `test_extraction_week6_fixes.py`, `test_concept_links.py`, `recovery/test_auto_recovery.py` |
| Configuration, contracts, known limitations | `batch-extraction.md`, `week6-extraction-concept-fixes.md`, `batch-load-test.md` |
| Pull request, review, passing CI | To do on GitHub |
| No secrets, private PDFs or model weights | Only generated papers were added |

## Known limitations

- **The limits are not a quality goal.** They were set a little below the scores measured
  in Week 6. They show when a change makes results worse, not that every paper works.
- **Concept scores vary a little between runs** (concept F1 on the tuning papers: 0.766
  here, 0.792 and 0.840 in other runs). A result just below a limit
  should be measured again before looking for a cause.
- **Small, synthetic papers**, and the answer keys still need to be checked by a person.
  Unseen papers follow in the final evaluation (#33).
- **Not covered:** the web pages, audio, and the Docker containers. CI builds and starts
  the containers, but does not check that `recovery` keeps running.
