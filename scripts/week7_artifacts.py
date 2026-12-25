"""Build and verify the narrow, permitted evaluation release bundle for issue #34."""

import argparse
import hashlib
import json
import re
import zipfile
from pathlib import Path

from scripts import week5_dataset as dataset
from scripts.week6_retention import is_junction, private_destination, safe_directory

ROOT = dataset.ROOT
VERSION = "v1"
CATALOG = "evaluation/manifests/v1.json"
SNAPSHOT = "evaluation/snapshots/v1.json"
POINTER = SNAPSHOT + ".dvc"
MANIFEST = "release-manifest.json"
# Freeze the reviewed Week 5 baseline rather than accepting silent changes to v1.
SNAPSHOT_SHA256 = "ccd55635703f0830d3f319bd8a898bd125e20538d9efb1fceeda1545ebce3126"
EXPECTED_COUNTS = {"development_papers": 2, "held_out_papers": 0, "questions": 6}


def json_bytes(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()


def reviewed_file(root, name, *, normalize=False):
    path = root / name
    safe_directory(path.parent)
    if path.is_symlink() or is_junction(path) or not path.is_file():
        raise ValueError("Approved artifact must be a regular file.")
    content = dataset.read_approved(root, name)
    return content.replace(b"\r\n", b"\n") if normalize else content


def approved_payload(root=ROOT):
    catalog_bytes = reviewed_file(root, CATALOG, normalize=True)
    catalog = json.loads(catalog_bytes)
    # Week 5 verifies permission, split, original PDF bytes and exact evidence offsets.
    snapshot = dataset.build_snapshot(root, catalog, VERSION)
    if dataset.sha256(snapshot) != SNAPSHOT_SHA256:
        raise ValueError("Reviewed v1 snapshot changed; a separately reviewed version is required.")
    parsed = json.loads(snapshot)
    if parsed["counts"] != EXPECTED_COUNTS:
        raise ValueError("Unexpected approved artifact counts.")
    pointer = reviewed_file(root, POINTER, normalize=True)
    match = re.fullmatch(
        rb"outs:\n- md5: ([0-9a-f]{32})\n  size: ([0-9]+)\n  hash: md5\n  path: v1\.json\n",
        pointer,
    )
    if not match or int(match[2]) != len(snapshot) or match[1].decode() != hashlib.md5(
        snapshot, usedforsecurity=False
    ).hexdigest():
        raise ValueError("DVC pointer does not identify the approved snapshot.")
    files = {CATALOG: catalog_bytes, SNAPSHOT: snapshot, POINTER: pointer}
    for row in parsed["papers"]:
        name, evidence = row["path"], row["permission_evidence"]
        files[name] = reviewed_file(root, name)
        files[evidence] = reviewed_file(root, evidence, normalize=True)
        if (
            dataset.sha256(files[name]) != row["sha256"]
            or dataset.sha256(files[evidence]) != row["permission_evidence_sha256"]
        ):
            raise ValueError("Permission evidence or original fixture changed.")
    manifest = {
        "format_version": 1,
        "dataset_version": VERSION,
        "purpose": "Project-original synthetic development fixtures only; not held-out evaluation",
        "counts": parsed["counts"],
        "planned_final": parsed["planned_final"],
        "parser": parsed["parser"],
        "snapshot_sha256": dataset.sha256(snapshot),
        "files": {
            name: {"size": len(data), "sha256": dataset.sha256(data)}
            for name, data in sorted(files.items())
        },
        "limits": [
            "No model results, private papers, user records, database dumps, or credentials.",
            "Final held-out results are separate and require owner and redistribution review.",
            "Reference question/answer labels are not model predictions or accuracy metrics.",
        ],
    }
    files[MANIFEST] = json_bytes(manifest)
    return files


def build(output, root=ROOT):
    files = approved_payload(root)
    output = private_destination(output)
    safe_directory(output.parent)
    if output.suffix.lower() != ".zip":
        raise ValueError("Choose a new .zip output path.")
    # Fixed metadata and uncompressed bytes make identical inputs reproducible across OSes.
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_STORED) as archive:
        for name, data in sorted(files.items()):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)
    return verify(output, root)


def verify(path, root=ROOT):
    path = Path(path)
    safe_directory(path.absolute().parent)
    if path.is_symlink() or is_junction(path) or not path.is_file():
        raise ValueError("Expected a regular bundle file.")
    expected = approved_payload(root)
    # Exact set, no duplicate entries, directories, unknown paths or extraction.
    # Size checks precede reads so oversized/malicious entries are refused.
    with zipfile.ZipFile(path) as archive:
        members = archive.infolist()
        if len(members) != len(expected) or set(archive.namelist()) != set(expected):
            raise ValueError("Unexpected or duplicate archive members.")
        for item in members:
            data = expected[item.filename]
            if (
                item.is_dir()
                or item.file_size != len(data)
                or item.external_attr >> 16 & 0o170000 != 0o100000
                or archive.read(item) != data
            ):
                raise ValueError("Bundle content or file type differs from reviewed input.")
    return {
        "status": "passed",
        "dataset_version": VERSION,
        "counts": EXPECTED_COUNTS,
        "files": len(expected),
        "bundle_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "held_out_evaluation_complete": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["build", "verify"])
    parser.add_argument("--bundle", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = build(args.bundle) if args.action == "build" else verify(args.bundle)
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, zipfile.BadZipFile):
        parser.exit(1, "ARTIFACT VERIFICATION BLOCKED: inspect approved inputs and bundle locally.\n")


if __name__ == "__main__":
    main()
