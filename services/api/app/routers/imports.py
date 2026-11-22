
from uuid import uuid4

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from redis.exceptions import RedisError

from app.services.import_progress import (
    create_import,
    get_import_progress,
    get_import_files,
    register_file,
    complete_file,
    assign_job,
)
from app.services.import_storage import stage_pdf
from app.services.import_worker import process_imported_pdf
from app.services.redis_client import get_import_queue

router = APIRouter(prefix="/papers/imports", tags=["Paper Imports"])


class CreateImportRequest(BaseModel):
    total: int = Field(gt=0, le=100000)


@router.post("", status_code=201)
def create_import_session(request: CreateImportRequest):
    try:
        import_id = create_import(request.total)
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
    file: UploadFile = File(...),
):
    file_id = str(uuid4())

    if file.content_type != "application/pdf":
        await file.close()
        raise HTTPException(
            status_code=415,
            detail="Only PDF uploads are supported.",
        )

    staged_path = None
    registered = False
    queued_successfully = False

    try:
        # 1. Save the PDF to shared storage.
        try:
            staged_path = await stage_pdf(
                file,
                import_id,
                file_id,
            )
        except ValueError as exc:
            status_code = (
                413 if "25 MB limit" in str(exc) else 400
            )
            raise HTTPException(
                status_code=status_code,
                detail=str(exc),
            ) from exc

        # 2. Register the file in Redis.
        register_file(import_id, file_id)
        registered = True

        
        # 3. Generate and register the RQ job ID before enqueueing.
        job_id = str(uuid4())
        assign_job(import_id, file_id, job_id)

        # 4. Submit the processing job using the registered ID.
        job = get_import_queue().enqueue(
            process_imported_pdf,
            import_id,
            file_id,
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
            status_code=404 if "not found" in str(exc).lower() else 409,
            detail=str(exc),
        ) from exc

    except RedisError as exc:
        # If registration succeeded but enqueue failed,
        # attempt to mark the file as failed.
        if registered:
            try:
                complete_file(import_id, file_id, "failed")
            except RedisError:
                pass

        raise HTTPException(
            status_code=503,
            detail="Import queue or progress service unavailable.",
        ) from exc

    except Exception as exc:
        if registered:
            try:
                complete_file(import_id, file_id, "failed")
            except Exception:
                pass

        raise HTTPException(
            status_code=500,
            detail="Unable to queue PDF for processing.",
        ) from exc

    finally:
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
    """Return the status of every registered PDF."""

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
