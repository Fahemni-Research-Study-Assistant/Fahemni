
from uuid import uuid4

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from redis.exceptions import RedisError

from app.accounts import CurrentUser
from app.services.import_progress import (
    create_import,
    get_import_progress,
    get_import_files,
    register_file,
    reject_file,
    fail_queued_file,
    assign_job,
)
from app.services.import_storage import stage_pdf
from app.services.import_worker import process_imported_pdf
from app.services.redis_client import get_import_queue


router = APIRouter(
    prefix="/papers/imports",
    tags=["Paper Imports"],
)


class CreateImportRequest(BaseModel):
    total: int = Field(gt=0, le=100000)


def record_rejection(import_id: str, file_id: str):
    """Record an upload rejected before worker processing."""
    try:
        reject_file(import_id, file_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=(
                404 if "not found" in str(exc).lower() else 409
            ),
            detail=str(exc),
        ) from exc
    except RedisError as exc:
        raise HTTPException(
            status_code=503,
            detail="Import progress service unavailable.",
        ) from exc


@router.post("", status_code=201)
def create_import_session(request: CreateImportRequest, user: CurrentUser):
    try:
        import_id = create_import(request.total, user.user_id)

    except RedisError as exc:
        raise HTTPException(
            status_code=503,
            detail="Import service unavailable",
        ) from exc

    return {
        "import_id": import_id,
        "total": request.total,
        "status": "created",
    }


@router.post("/{import_id}/files", status_code=202)
async def upload_import_file(
    import_id: str,
    user: CurrentUser,
    file: UploadFile = File(...),
):
    file_id = str(uuid4())

    if file.content_type != "application/pdf":
        await file.close()
        record_rejection(import_id, file_id)

        raise HTTPException(
            status_code=415,
            detail="Only PDF uploads are supported.",
        )

    staged_path = None
    registered = False
    queued_successfully = False
    job_id = None

    try:
        get_import_progress(import_id)
        # 1. Stage and validate the PDF.
        try:
            staged_path = await stage_pdf(
                file,
                import_id,
                file_id,
            )
        except ValueError as exc:
            record_rejection(import_id, file_id)

            status_code = (
                413 if "25 MB limit" in str(exc) else 400
            )

            raise HTTPException(
                status_code=status_code,
                detail=str(exc),
            ) from exc

        # 2. Register the validated file.
        register_file(import_id, file_id)
        registered = True

        # 3. Assign a unique RQ job ID.
        job_id = str(uuid4())

        assign_job(
            import_id,
            file_id,
            job_id,
        )

        # 4. Enqueue the processing job.
        job = get_import_queue().enqueue(
            process_imported_pdf,
            import_id,
            file_id,
            filename=file.filename or "imported.pdf",
            owner_id=str(user.user_id) if user.user_id else None,
            job_id=job_id,
        )

        queued_successfully = True

        return {
            "import_id": import_id,
            "file_id": file_id,
            "job_id": job.id,
            "status": "queued",
        }

    except HTTPException:
        raise

    except ValueError as exc:
        raise HTTPException(
            status_code=(
                404
                if "not found" in str(exc).lower()
                else 409
            ),
            detail=str(exc),
        ) from exc

    except RedisError as exc:
        if registered and job_id:
            try:
                fail_queued_file(
                    import_id,
                    file_id,
                    job_id,
                )
            except Exception:
                pass

        raise HTTPException(
            status_code=503,
            detail="Import queue or progress service unavailable.",
        ) from exc

    except Exception as exc:
        if registered and job_id:
            try:
                fail_queued_file(
                    import_id,
                    file_id,
                    job_id,
                )
            except Exception:
                pass

        raise HTTPException(
            status_code=500,
            detail="Unable to queue PDF for processing.",
        ) from exc

    finally:
        await file.close()
        if staged_path is not None and not queued_successfully:
            staged_path.unlink(missing_ok=True)


@router.get("/{import_id}")
def get_import_session(import_id: str):
    try:
        return get_import_progress(import_id)

    except ValueError as exc:
        raise HTTPException(
            status_code=404,
            detail="Import session not found",
        ) from exc

    except RedisError as exc:
        raise HTTPException(
            status_code=503,
            detail="Import service unavailable",
        ) from exc


@router.get("/{import_id}/files")
def get_import_file_statuses(import_id: str):
    """Return the individual status of every uploaded file."""
    try:
        return get_import_files(import_id)

    except ValueError as exc:
        raise HTTPException(
            status_code=404,
            detail="Import session not found",
        ) from exc

    except RedisError as exc:
        raise HTTPException(
            status_code=503,
            detail="Import service unavailable",
        ) from exc
