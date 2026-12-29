# Versioned evaluation data (Week 5, issue #24)

The tracked catalog in `manifests/v1.json` is the reviewable source of truth.
Its two PDF inputs already exist in the repository; their generator scripts
explicitly document original authorship. They are synthetic **development**
fixtures, not unseen research papers. The six question/answer records are
manually authored from the fixture text; the validator verifies evidence
coordinates, not semantic answer quality. No private PDFs, users' notes or
actual model outputs are present.

The deterministic snapshot includes the file and permission-evidence SHA-256,
stable dataset paper IDs, access status, split, question IDs, reference answers,
page numbers, exact evidence quotes and zero-based/exclusive-end character
offsets into PyMuPDF raw page text. These stable source IDs are catalog
identifiers, not runtime-generated paper UUIDs or passage IDs. Import a source
and map by its content hash and page before using an API citation.

From the repository root, with Python 3.12:

```powershell
python -m pip install -r requirements-week5.txt
python -m scripts.week5_dataset materialize
dvc add evaluation/snapshots/v1.json
git diff --exit-code -- evaluation/snapshots/v1.json.dvc
dvc status
Remove-Item evaluation/snapshots/v1.json
dvc checkout evaluation/snapshots/v1.json.dvc
python -m scripts.week5_dataset verify
```

Use the virtual environment recommended in the Week 5 documentation. The
generated snapshot and DVC local cache are ignored by Git; the catalog, DVC
pointer and configuration are tracked. DVC's pointer uses MD5 as its content
address; the catalog uses SHA-256 to verify each source. No DVC remote is
configured, so initial checkout of data on a clean clone is done by regenerating
from the committed catalog and PDFs, then populating the local cache with
`dvc add`. This is intentional: no cloud credentials, remote storage or
private data are required. No `dvc push` is needed.

## Team handoff

| Count | Version v1 | Final plan |
|---|---:|---:|
| Development papers | 2 synthetic | 10 |
| Held-out papers | 0 | 10 |
| Reference questions | 6 | 60 |

Rana (#22), Rama (#23) and Wesal (#21) can use this baseline for development
and submit reviewed metadata/permission evidence for more sources. The real
evaluation set and metrics are not supplied in the branch snapshots. Do not
label a paper already used for development as held-out. Keep held-out labels
access-controlled until frozen evaluation (separate approved version/branch or
access-controlled DVC storage; never publish private/copyright-restricted data).
The validator is intentionally limited to the two explicitly approved fixtures;
extending the catalog requires a reviewed change to its source allowlist and
permission/split policy first. Preserve v1 rather than silently editing it:
make a new catalog/version and a new DVC pointer for reviewed changes.
Do not commit generated data, the DVC cache, raw experiment logs or backups.

## Final handoff candidate (v2, issue #34 follow-up)

The v1 catalog and pointer above remain unchanged. See
[the final handoff guide](../docs/api/week7-evaluation-handoff.md) for the
separate v2 catalog, DVC snapshot, recorded evaluation links, and release gates.
This is a metadata handoff, not a new model evaluation or a redistribution
license. The held-out PDFs and raw result content are deliberately excluded.
