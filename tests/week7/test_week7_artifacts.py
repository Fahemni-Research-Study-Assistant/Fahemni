import json
import shutil
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import week6_retention as retention
from scripts import week7_artifacts as artifacts

ROOT = Path(__file__).resolve().parents[2]


def test_release_bundle_reproducible_and_verified(tmp_path):
    a, b = tmp_path / "a.zip", tmp_path / "b.zip"
    report = artifacts.build(a)
    assert artifacts.build(b) == report
    assert a.read_bytes() == b.read_bytes()
    assert artifacts.verify(a) == report
    assert report["counts"] == {"development_papers": 2, "held_out_papers": 0, "questions": 6}
    assert report["held_out_evaluation_complete"] is False
    with zipfile.ZipFile(a) as z:
        manifest = json.loads(z.read(artifacts.MANIFEST))
        assert set(z.namelist()) == set(manifest["files"]) | {artifacts.MANIFEST}
        for filename, metadata in manifest["files"].items():
            data = z.read(filename)
            assert metadata["sha256"] == artifacts.dataset.sha256(data)
            assert metadata["size"] == len(data)
    with pytest.raises(FileExistsError):
        artifacts.build(a)


@pytest.mark.parametrize("change", ["extra", "duplicate", "missing", "modified", "traversal"])
def test_bundle_refuses_wrong_inventory_and_tampering(tmp_path, change):
    path = tmp_path / "bad.zip"
    files = artifacts.approved_payload()
    if change == "extra":
        files["private/.env"] = b"not allowed"
    elif change == "missing":
        del files[artifacts.POINTER]
    elif change == "modified":
        files[artifacts.SNAPSHOT] += b"modified"
    elif change == "traversal":
        files["../private.pdf"] = b"not allowed"
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
        if change == "duplicate":
            with pytest.warns(UserWarning):
                z.writestr(artifacts.POINTER, files[artifacts.POINTER])
    with pytest.raises(ValueError):
        artifacts.verify(path)


@pytest.fixture
def input_copy(tmp_path):
    paths = [artifacts.CATALOG, artifacts.POINTER, *artifacts.dataset.APPROVED,
             *artifacts.dataset.APPROVED.values()]
    for path in paths:
        destination = tmp_path / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / path, destination)
    return tmp_path


@pytest.mark.parametrize("change", ["pointer", "pdf", "permission", "heldout", "new-label"])
def test_changed_approved_input_blocks_package(input_copy, change):
    root = input_copy
    if change == "pointer":
        (root / artifacts.POINTER).write_text("outs: []\n")
    elif change in {"pdf", "permission"}:
        path = next(iter(artifacts.dataset.APPROVED if change == "pdf"
                         else artifacts.dataset.APPROVED.values()))
        with (root / path).open("ab") as stream:
            stream.write(b"modified")
    else:
        path = root / artifacts.CATALOG
        data = json.loads(path.read_text())
        if change == "heldout":
            data["papers"][0]["split"] = "held_out"
        else:
            data["papers"][0]["questions"][0]["answer"] = "Different answer"
        path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        artifacts.approved_payload(root)


def test_crlf_text_normalizes_and_untracked_private_files_never_packaged(input_copy):
    expected = artifacts.approved_payload(input_copy)
    for name in [artifacts.CATALOG, artifacts.POINTER, *artifacts.dataset.APPROVED.values()]:
        path = input_copy / name
        path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    (input_copy / ".env").write_text("SECRET=do-not-export")
    (input_copy / "private.pdf").write_bytes(b"not approved")
    assert artifacts.approved_payload(input_copy) == expected


def test_packaging_cannot_write_tracked_repo_source():
    with pytest.raises(ValueError, match="outside"):
        artifacts.build(ROOT / "evaluation/should-not-exist.zip")

def test_bundle_build_verify_without_path_is_junction(tmp_path, monkeypatch):
    # Emulate the missing pathlib method on Python 3.11, including on 3.12 CI.
    monkeypatch.delattr(Path, "is_junction", raising=False)
    bundle = tmp_path / "compatible.zip"
    assert artifacts.build(bundle) == artifacts.verify(bundle)
    assert not retention.is_junction(bundle)
    assert not retention.is_junction(tmp_path / "missing")


@pytest.mark.parametrize("tag,expected", [(0xA0000003, True), (0xA000000C, False), (0, False)])
def test_junction_fallback_uses_windows_reparse_tag(tmp_path, monkeypatch, tag, expected):
    monkeypatch.delattr(Path, "is_junction", raising=False)
    monkeypatch.setattr(Path, "lstat", lambda self: SimpleNamespace(st_reparse_tag=tag))
    assert retention.is_junction(tmp_path) is expected


def test_junction_fallback_refuses_linked_directory(tmp_path, monkeypatch):
    monkeypatch.delattr(Path, "is_junction", raising=False)
    target = tmp_path / "real"
    target.mkdir()
    link = tmp_path / "link"
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("Symlink creation unavailable.")
    with pytest.raises(ValueError, match="without links or junctions"):
        retention.safe_directory(link)
