
import os
from pathlib import Path
from uuid import UUID

from fastapi import UploadFile

from app.services.pdf_validator import MAX_FILE_SIZE


IMPORT_DIR = Path(
    os.environ.get("IMPORT_DIR", "/data/imports")
)


async def stage_pdf(
    file: UploadFile,
    import_id: str,
    file_id: str,
) -> Path:
    """Save one uploaded PDF to shared temporary storage."""

    UUID(import_id)
    UUID(file_id)

    if file.content_type != "application/pdf":
        raise ValueError("Only PDF uploads are supported")

    folder = IMPORT_DIR / import_id
    folder.mkdir(parents=True, exist_ok=True)

    path = folder / f"{file_id}.pdf"
    size = 0

    try:
        with path.open("xb") as destination:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)

                if size > MAX_FILE_SIZE:
                    raise ValueError("PDF exceeds the 100 MB limit")

                destination.write(chunk)

        return path

    except FileExistsError:
        raise
    except BaseException:
        path.unlink(missing_ok=True)
        raise

    finally:
        await file.close()

