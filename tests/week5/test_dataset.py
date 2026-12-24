import copy
import json
from pathlib import Path

import pytest

from scripts import week5_dataset as dataset

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def catalog():
    return json.loads((ROOT / "evaluation/manifests/v1.json").read_text(encoding="utf-8"))


def test_real_manifest_is_deterministic_and_source_linked(catalog):
    first = dataset.build_snapshot(ROOT, catalog, "v1")
    assert dataset.build_snapshot(ROOT, catalog, "v1") == first
    snapshot = json.loads(first)
    assert snapshot["counts"] == {"development_papers": 2, "held_out_papers": 0, "questions": 6}
    assert snapshot["planned_final"] == dataset.PLANNED
    for paper in snapshot["papers"]:
        with dataset.pymupdf.open(ROOT / paper["path"]) as pdf:
            for q in paper["questions"]:
                text = pdf[q["page"] - 1].get_text("text")
                assert text[q["start_offset"] : q["end_offset"]] == q["quote"]
                assert q["source_id"] == f"{paper['id']}:p{q['page']}"


@pytest.mark.parametrize(
    "change, message",
    [
        ("unapproved", "Unapproved"),
        ("hash", "SHA-256"),
        ("heldout", "held-out"),
        ("duplicate_paper", "duplicate paper"),
        ("duplicate_hash", "Duplicate PDF"),
        ("duplicate_question", "Duplicate question"),
        ("missing_quote", "missing or ambiguous"),
        ("page", "Invalid evidence page"),
        ("version", "Version"),
        ("private_extra", "Unexpected manifest fields"),
        ("permission", "Unapproved"),
    ],
)
def test_manifest_refuses_bad_inputs(catalog, change, message):
    row = catalog["papers"][0]
    if change == "unapproved":
        row["path"] = "uploads/private.pdf"
    elif change == "hash":
        row["sha256"] = "0" * 64
    elif change == "heldout":
        row["split"] = "held_out"
    elif change == "duplicate_paper":
        catalog["papers"].append(copy.deepcopy(row))
    elif change == "duplicate_hash":
        duplicate = copy.deepcopy(row)
        duplicate["id"] = "different-id"
        catalog["papers"].append(duplicate)
    elif change == "duplicate_question":
        row["questions"].append(copy.deepcopy(row["questions"][0]))
    elif change == "missing_quote":
        row["questions"][0]["quote"] = "Not present in this document."
    elif change == "page":
        row["questions"][0]["page"] = 100
    elif change == "version":
        catalog["dataset_version"] = "v2"
    elif change == "private_extra":
        row["private_note"] = "unapproved content"
    elif change == "permission":
        row["permission"] = "unknown"
    with pytest.raises(ValueError, match=message):
        dataset.build_snapshot(ROOT, catalog, "v1")


def test_materialize_does_not_replace_modified_version(tmp_path, monkeypatch, catalog):
    source = tmp_path / "evaluation/manifests/v1.json"
    source.parent.mkdir(parents=True)
    source.write_text(json.dumps(catalog))
    monkeypatch.setattr(dataset, "build_snapshot", lambda *_: b"verified\n")
    dataset.materialize(tmp_path, "v1")
    dataset.materialize(tmp_path, "v1", verify=True)
    target = tmp_path / "evaluation/snapshots/v1.json"
    target.write_bytes(b"changed")
    with pytest.raises(ValueError, match="differs"):
        dataset.materialize(tmp_path, "v1")
    assert target.read_bytes() == b"changed"


def test_permission_hash_is_independent_of_line_endings(catalog, monkeypatch):
    original_read = dataset.read_approved

    def read_with_line_endings(root, relative, ending):
        data = original_read(root, relative)
        if relative in dataset.APPROVED.values():
            data = data.replace(b"\r\n", b"\n").replace(b"\n", ending)
        return data

    monkeypatch.setattr(
        dataset,
        "read_approved",
        lambda root, relative: read_with_line_endings(root, relative, b"\n"),
    )
    lf_snapshot = dataset.build_snapshot(ROOT, catalog, "v1")

    monkeypatch.setattr(
        dataset,
        "read_approved",
        lambda root, relative: read_with_line_endings(root, relative, b"\r\n"),
    )
    crlf_snapshot = dataset.build_snapshot(ROOT, catalog, "v1")

    assert lf_snapshot == crlf_snapshot