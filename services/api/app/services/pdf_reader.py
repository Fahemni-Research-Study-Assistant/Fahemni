
from fastapi import HTTPException, UploadFile

from app.services.pdf_validator import MAX_FILE_SIZE


async def read_pdf_upload(file: UploadFile) -> bytes:
    """Read one uploaded PDF with a strict size limit."""
    if file.content_type != "application/pdf":
        raise HTTPException(
            status_code=415,
            detail="Only PDF uploads are supported.",
        )

    data = bytearray()

    try:
        while chunk := await file.read(1024 * 1024):
            data.extend(chunk)

            if len(data) > MAX_FILE_SIZE:
                raise HTTPException(
                    status_code=413,
                    detail="PDF exceeds the 100 MB limit.",
                )

        return bytes(data)
    finally:
        await file.close()

