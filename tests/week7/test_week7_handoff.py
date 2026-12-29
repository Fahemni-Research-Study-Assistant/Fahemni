"""V2 metadata catalog regression tests; no DB or model required."""
import json
import shutil
import zipfile

import pytest

from scripts import week7_handoff as h


@pytest.fixture
def candidate(tmp_path):
    names = {h.CATALOG, h.POINTER, *h.SOURCES, *h.APPROVED, *h.APPROVED.values()}
    for name in names:
        dst = tmp_path / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(h.ROOT / name, dst)
    return tmp_path


def test_reviewed_catalog_counts_and_separate_results():
    snapshot = h.build_snapshot()
    assert snapshot["counts"] == {
        "development_pdfs": 10, "development_reference_questions": 10,
        "development_model_cases_run_on_v2": 0, "held_out_papers_reported": 10,
        "held_out_cases_reported": 50, "held_out_answerable": 40,
        "held_out_unanswerable": 10, "held_out_distinct_question_formulations": 41,
        "combined_reference_and_reported_cases": 60, "combined_distinct_formulations": 51,
    }
    assert snapshot["release_approval"] == "pending"
    assert len({r["sha256"] for r in snapshot["development"]} |
               {r["pdf_sha256"] for r in snapshot["held_out_metadata"]}) == 20
    assert "questions" not in snapshot["held_out_metadata"][0]
    assert snapshot["historical_evaluations"]["rama_week7"]["batch_repeat"]["finished"] == 59
    assert snapshot["historical_evaluations"]["rana_week7"]["metrics"]["answer_correct_proxy"] == .1
    assert snapshot["historical_evaluations"]["wesal_week7"]["external_calls_mocked"]
    assert snapshot["historical_evaluations"]["rana_week5"]["generation_cases"] == 36


def test_snapshot_pointer_and_no_overwrite(candidate):
    data = h.materialize(candidate)
    assert h.materialize(candidate) == data
    assert h.pointer_bytes(data) == h.read(candidate, h.POINTER)
    (candidate / h.SNAPSHOT).write_bytes(b"changed")
    with pytest.raises(ValueError, match="overwrite"):
        h.materialize(candidate)


def test_crlf_normalized_and_binary_unchanged(candidate):
    expected = h.snapshot_bytes(candidate)
    for name in (h.CATALOG, h.POINTER, *h.SOURCES, *set(h.APPROVED.values())):
        path = candidate / name
        path.write_bytes(h.normalized(path.read_bytes()).replace(b"\n", b"\r\n"))
    assert h.snapshot_bytes(candidate) == expected
    assert h.verified_payload(candidate)[h.SNAPSHOT] == expected


@pytest.mark.parametrize("name", [h.POINTER, *h.SOURCES, *h.APPROVED, *set(h.APPROVED.values())])
def test_modified_pinned_inputs_rejected(candidate, name):
    with (candidate / name).open("ab") as stream:
        stream.write(b"changed")
    with pytest.raises(ValueError):
        h.verified_payload(candidate)


@pytest.mark.parametrize("change", ["unknown", "duplicate", "wrong-answer", "private", "traversal"])
def test_bad_catalog_rejected(candidate, change):
    path = candidate / h.CATALOG
    data = json.loads(path.read_text())
    if change == "duplicate":
        data["development"][1] = data["development"][0]
    elif change == "unknown":
        data["evidence"]["unknown.json"] = "0" * 64
    elif change == "wrong-answer":
        data["development"][0]["question"]["answer"] = "not in the provided quote"
    elif change == "private":
        data["development"][0]["private"] = "do not publish"
    else:
        data["development"][0]["path"] = "../private.pdf"
    path.write_bytes(h.json_bytes(data))
    with pytest.raises(ValueError):
        h.verified_payload(candidate)


def test_metadata_bundle_exact_deterministic_and_private_exclusion(candidate, tmp_path):
    (candidate / ".env").write_text("PRIVATE=not-in-bundle")
    a, b = tmp_path / "one.zip", tmp_path / "two.zip"
    stamp = h.bundle(a, candidate)
    assert h.bundle(b, candidate) == stamp
    assert h.verify_bundle(a, candidate) == stamp
    assert a.read_bytes() == b.read_bytes()
    with zipfile.ZipFile(a) as z:
        assert set(z.namelist()) == {h.CATALOG, h.SNAPSHOT, h.POINTER}
        assert b"not-in-bundle" not in a.read_bytes()
        assert b"personal mobile phone serial" not in a.read_bytes()
    with pytest.raises(FileExistsError):
        h.bundle(a, candidate)


@pytest.mark.parametrize("change", ["extra", "duplicate", "modified", "missing", "traversal"])
def test_bundle_tampering_rejected(candidate, tmp_path, change):
    archive = tmp_path / "tampered.zip"
    h.bundle(archive, candidate)
    with zipfile.ZipFile(archive) as z:
        payload = [(i, z.read(i)) for i in z.infolist()]
    archive.unlink()
    with zipfile.ZipFile(archive, "w") as z:
        for i, data in payload:
            if change == "missing" and i.filename == h.CATALOG:
                continue
            z.writestr(i, b"tampered" if change == "modified" and i.filename == h.CATALOG else data)
        if change == "extra":
            z.writestr("secret.env", "private")
        elif change == "traversal":
            z.writestr("../private", "private")
        elif change == "duplicate":
            with pytest.warns(UserWarning):
                z.writestr(*payload[0])
    with pytest.raises(ValueError):
        h.verify_bundle(archive, candidate)
