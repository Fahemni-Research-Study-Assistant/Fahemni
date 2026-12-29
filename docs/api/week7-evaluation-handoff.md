# Week 7 final evaluation handoff (issue #34 follow-up)

## Scope

This follow-up is based on the supplied integrated main repository snapshot.
It preserves the original v1 manifest, DVC pointer, approved PDF hashes,
release bundle, database schema, and Week 5–7 verification tools. It adds
a **candidate v2 metadata catalog**, reproducible snapshot and metadata ZIP,
not a new model run or a certification of final deployment.

| Evidence | Scope and status |
|---|---|
| Development PDF references | 10 project-original synthetic PDFs; one question per PDF. Seven existing development fixtures and three new synthetic fixtures. Six v1 references remain in v1; two are reused in v2. The new v2 reference set has not been run through the model. |
| Held-out RAG | 10 owner-declared held-out papers, 50 paper-specific question cases (40 answerable, 10 unanswerable), 41 distinct formulations. Historical run, not repeated or retuned. |
| Combined inventory | 60 reference/reported cases, 51 distinct question formulations. This is not 60 newly evaluated or unique questions; the 10 v2 development cases still need evaluation if the team requires results on this precise set. |
| Week 5 RAG | Separate synthetic text benchmark: 2 text papers, 18 questions, 36 generation cases comparing BM25 and BGE. Not counted as v2 PDF model cases. |
| Final extraction and concepts | Rama's two recorded evaluation rounds (8 synthetic extraction, 5 synthetic concept, 5 real extraction papers per round) and repeat batch run: 60 attempted, 59 finished, 1 intentional blank failure. First batch report had a capture error; repeat JSON is linked. |
| Final ingestion | Wesal's reported 15 targeted tests and 624 integrated passes, 2 skips, 0 failures. External DOI/arXiv requests were mocked. |
| Staging | Not verified by this catalog. Existing read-only provenance and recovery scripts remain the staging tools. |

Rana's RAG scores, including the 10% lexical answer-correctness proxy,
90% false abstention, and low citation recall/precision, remain unchanged.
Do not tune against the historical held-out set. These results describe the
evaluated configuration, not necessarily the current service or staging build.

## Inventory and privacy

- `evaluation/manifests/v2.json`: explicit source allowlist, exact PDF hashes,
  generator fingerprints, reference labels and LF-normalized evidence hashes.
- `evaluation/development/v2/`: three short original synthetic development
  PDFs and their generator. Models, values and examples are illustrative, not
  measurements. These are candidate fixtures for review, not new research papers.
- `evaluation/snapshots/v2.json.dvc`: deterministic snapshot pointer.
- `scripts/week7_handoff.py`: verifies linked files, exact fixture bytes, unique
  source and question identity, distinct development/held-out hashes, page
  coordinates, expected counts, frozen historical evidence, and bundle contents.
- `tests/week7/test_week7_handoff.py`: regression and tampering tests.

The historical held-out PDFs are not part of the released metadata ZIP.
Only source identifiers, public source URLs, declared PDF hashes, question
counts and aggregate measurements are included; no held-out question/answer
or evidence quotes, raw model outputs, private local paths, external PDFs,
user records, secrets, logs, or database dumps. Rama's paper licensing is
owner-reported, not independently verified. ArXiv access alone is not a
redistribution license. The catalog does not prove lack of previous model
exposure or prior team use; Rana must confirm split isolation.

Historical reports and result files are pinned and linked rather than
copied wholesale. Later changes to any pinned evidence intentionally block
verification: review and version a successor rather than rewriting history.
Text fingerprints normalize CRLF/lone CR to LF; PDFs are always hashed as bytes.
The reviewed v2 pointer also pins the parsed PyMuPDF snapshot. Neither a
matching hash nor a successful build grants permission to publish.

## Local commands (PowerShell)

From an updated branch based on main, with the existing isolated Python
3.12 environment:

```powershell
$py = ".\.venv-week5\Scripts\python.exe"
& $py -m pip install -r requirements-week7.txt
$env:DVC_NO_ANALYTICS = "true"
& $py -m ruff check scripts/week7_handoff.py evaluation/development/v2/make_papers.py tests/week7/test_week7_handoff.py
& $py -m pytest tests/week7/test_week7_handoff.py -v -rs
& $py -m scripts.week7_handoff materialize
& $py -m dvc add evaluation/snapshots/v2.json
git diff --exit-code -- evaluation/snapshots/v2.json.dvc
& $py -m scripts.week7_handoff verify

New-Item -ItemType Directory -Force -Path tmp | Out-Null
$bundle = Join-Path (Get-Location) ("tmp\fahemni-v2-metadata-" + [guid]::NewGuid().ToString("N") + ".zip")
& $py -m scripts.week7_handoff bundle --bundle "$bundle"
& $py -m scripts.week7_handoff verify-bundle --bundle "$bundle"
Get-FileHash -Algorithm SHA256 "$bundle"
Remove-Item Env:DVC_NO_ANALYTICS -ErrorAction SilentlyContinue
```

Stop if a command fails. No DVC remote, upload, model download or live service
is needed. Do not commit the generated snapshot or ZIP. The CI workflow also
checks the v2 pointer and ZIP alongside the original v1 workflow.

## Release handoff and staging acceptance

The metadata ZIP is a review artifact, not an approval. Before release:

1. Salma and the evaluation owners review the ten development fixture labels,
   source permissions, planned scope and split separation. Keep synthetic and
   real-paper counts explicit. Rana decides whether to run the v2 development
   questions using the frozen baseline (or a separately documented new run).
   Do not replace the previous held-out results.
2. Wesal verifies access/licensing decisions for permitted sources; Rana and
   Rama confirm the reported configurations and historical metrics. Record
   actual owner approvals and any additional evaluation evidence in a separate
   reviewed release record. Do not change the v1 catalog or pretend pending
   permissions are approved.
3. Run the full Week 5–7 database test suites with PostgreSQL required, as
   documented in [Week 7 provenance](week7-final-provenance.md#2-local-reproducibility).
   Use a disposable PostgreSQL instance/database and the existing fixture
   safety guards. Never run destructive migration/restore commands on live data.
4. Coordinate with Rawan and Rama on the final staging deployment. Record the
   actual commit SHA, Alembic head, date and environment. Establish a controlled
   maintenance window, verified private backup, independent restored candidate
   and rollback copy using [Week 6 runbook](week6-database-release.md).
5. With DATABASE_URL pointing privately at the verified isolated restored
   candidate and the actual migration head, run the read-only
   `python -m scripts.week7_provenance --expected-head <verified-head> --catalog-version v2`.
   For the synthetic acceptance dataset containing all ten v2 development PDFs use `--require-coverage`. The test covers both versions; v1 remains the default. Record any
   unexercised coverage; never treat a pass on an empty database as acceptance.
   Verify persisted records after application restart, job recovery and restore.
   Keep backups, raw database results and connection credentials private.
6. Share only approved sanitized results with Rawan for the final report,
   deployment and release. A candidate or passing synthetic tests must not be
   described as a verified staging deployment. Actual staging acceptance and
   permission approval are still pending until the team performs them.

The existing v1 synthetic package is independently reproducible; do not replace
it with this v2 metadata ZIP or use new development PDFs to retune the held-out
evaluation. No GitHub write or DVC push is required for local verification.
