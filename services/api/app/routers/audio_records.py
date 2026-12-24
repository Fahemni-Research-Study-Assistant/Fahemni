"""Audio storage API. Does not enqueue jobs or synthesize speech."""

import re
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, Response, UploadFile
from pydantic import ValidationError
from sqlalchemy import select

from app.audio_models import AudioRecord
from app.audio_schemas import AudioComplete, AudioWrite
from app.models import Paper
from app.routers.study import StudyDB
from app.services import audio_store as store
from app.services import workflow_store as workflow

router = APIRouter(tags=["Audio persistence"])


@router.post("/papers/{paper_id}/audio-records", status_code=201)
def create_audio_record(paper_id: UUID, payload: AudioWrite, db: StudyDB):
    record = store.create_record(db, paper_id, payload)
    result = store.record_dict(db, record)
    db.commit()
    return result


@router.get("/papers/{paper_id}/audio-records")
def list_audio_records(
    paper_id: UUID, db: StudyDB, offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500)
):
    workflow.require(db, Paper, paper_id)
    rows = db.scalars(
        select(AudioRecord)
        .where(AudioRecord.paper_id == paper_id)
        .order_by(AudioRecord.created_at, AudioRecord.audio_id)
        .offset(offset)
        .limit(limit)
    ).all()
    return [store.record_dict(db, row) for row in rows]


@router.get("/audio-records/{audio_id}")
def read_audio_record(audio_id: UUID, db: StudyDB):
    return store.record_dict(db, workflow.require(db, AudioRecord, audio_id))


@router.post("/audio-records/{audio_id}/complete")
async def complete_audio_record(
    audio_id: UUID,
    db: StudyDB,
    payload: Annotated[str, Form(max_length=1000000)],
    file: Annotated[UploadFile, File()],
):
    try:
        try:
            value = AudioComplete.model_validate_json(payload)
        except ValidationError as exc:
            raise HTTPException(422, "Invalid audio completion payload.") from exc
        data = bytearray()
        while chunk := await file.read(1024 * 1024):
            data.extend(chunk)
            if len(data) > store.MAX_AUDIO_BYTES:
                raise HTTPException(413, "Audio exceeds the 25 MiB storage limit.")
        record = store.complete_record(db, audio_id, value, bytes(data), file.content_type)
        result = store.record_dict(db, record)
        db.commit()
        return result
    finally:
        await file.close()


def byte_range(header, size):
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", header)
    if not match or not any(match.groups()):
        raise ValueError("Invalid range")
    first, last = match.groups()
    if first:
        start, end = int(first), min(int(last) if last else size - 1, size - 1)
    else:
        start, end = max(0, size - int(last)), size - 1
    if start > end or start >= size:
        raise ValueError("Unsatisfiable range")
    return start, end


@router.get("/audio-records/{audio_id}/content")
def audio_content(audio_id: UUID, request: Request, db: StudyDB):
    record = workflow.require(db, AudioRecord, audio_id)
    if record.audio_data is None:
        raise HTTPException(409, "Audio output is not complete.")
    data = record.audio_data
    headers = {
        "Accept-Ranges": "bytes",
        "ETag": f'"{record.audio_sha256}"',
        "Cache-Control": "private, no-cache",
        "X-Content-Type-Options": "nosniff",
    }
    if "range" in request.headers:
        try:
            start, end = byte_range(request.headers["range"], len(data))
        except ValueError:
            return Response(
                status_code=416, headers={**headers, "Content-Range": f"bytes */{len(data)}"}
            )
        return Response(
            data[start : end + 1],
            status_code=206,
            media_type=record.media_type,
            headers={**headers, "Content-Range": f"bytes {start}-{end}/{len(data)}"},
        )
    return Response(data, media_type=record.media_type, headers=headers)
