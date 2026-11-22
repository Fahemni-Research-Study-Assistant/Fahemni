
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import UploadFile

from app.services import import_storage


@pytest.fixture
def storage(tmp_path, monkeypatch):
    monkeypatch.setattr(import_storage, "IMPORT_DIR", tmp_path)
    return tmp_path


def make_upload(name, data, content_type="application/pdf"):
    return UploadFile(
        filename=name,
        file=BytesIO(data),
        headers={"content-type": content_type},
    )


@pytest.mark.anyio
async def test_stage_valid_pdf(storage):
    data = (
        Path(__file__).parent
        / "fixtures"
        / "sample_multi_page.pdf"
    ).read_bytes()

    import_id = str(uuid4())
    file_id = str(uuid4())

    path = await import_storage.stage_pdf(
        make_upload("paper.pdf", data),
        import_id,
        file_id,
    )

    assert path.exists()
    assert path.read_bytes() == data
    assert path == storage / import_id / f"{file_id}.pdf"


@pytest.mark.anyio
async def test_stage_oversized_pdf(storage, monkeypatch):
    monkeypatch.setattr(import_storage, "MAX_FILE_SIZE", 10)

    import_id = str(uuid4())
    file_id = str(uuid4())

    with pytest.raises(ValueError, match="100 MB limit"):
        await import_storage.stage_pdf(
            make_upload("large.pdf", b"%PDF-" + b"x" * 20),
            import_id,
            file_id,
        )

    assert not (storage / import_id / f"{file_id}.pdf").exists()


@pytest.mark.anyio
async def test_stage_wrong_file_type(storage):
    import_id = str(uuid4())
    file_id = str(uuid4())

    with pytest.raises(ValueError, match="Only PDF"):
        await import_storage.stage_pdf(
            make_upload("notes.txt", b"hello", "text/plain"),
            import_id,
            file_id,
        )

    assert not (storage / import_id / f"{file_id}.pdf").exists()


@pytest.mark.anyio
async def test_stage_invalid_identifiers(storage):
    with pytest.raises(ValueError):
        await import_storage.stage_pdf(
            make_upload("paper.pdf", b"%PDF-1.4"),
            "../outside",
            str(uuid4()),
        )


@pytest.mark.anyio
async def test_stage_does_not_overwrite(storage):
    import_id = str(uuid4())
    file_id = str(uuid4())

    folder = storage / import_id
    folder.mkdir()
    path = folder / f"{file_id}.pdf"
    path.write_bytes(b"existing")

    with pytest.raises(FileExistsError):
        await import_storage.stage_pdf(
            make_upload("paper.pdf", b"new"),
            import_id,
            file_id,
        )

    assert path.read_bytes() == b"existing"

