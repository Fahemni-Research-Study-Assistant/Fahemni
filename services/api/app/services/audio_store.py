"""Atomic persistence with existing workflow leases, revisions and retries."""

import hashlib
import io
import wave

from fastapi import HTTPException
from sqlalchemy import func, select

from app.audio.podcast_plan import podcast_segments, script_response
from app.audio.synth import AudioInput, SynthesisError
from app.audio_models import AudioRecord, AudioSource
from app.concepts.grounding import locate_quote
from app.models import Job, Paper, Passage
from app.services import workflow_store as workflow
from app.workflow_models import WorkflowJob

MAX_AUDIO_BYTES = 25 * 1024 * 1024


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def record_dict(db, record):
    job = workflow.require(db, Job, record.job_id)
    state = workflow.require(db, WorkflowJob, record.job_id)
    sources = db.scalars(
        select(AudioSource)
        .where(AudioSource.audio_id == record.audio_id)
        .order_by(AudioSource.position)
    ).all()
    return {
        **workflow.columns(record, exclude=("audio_data",)),
        "sources": [workflow.columns(source) for source in sources],
        "job": workflow.job_dict(db, job, state),
        "content_url": f"/audio-records/{record.audio_id}/content"
        if record.byte_count is not None
        else None,
    }


def validate_sources(db, paper_id, payload):
    validated = []
    previous = None
    for item in payload.sources:
        # Offsets address a stored page, as in #16. Reject ambiguous page stores.
        pages = db.scalars(
            select(Passage).where(
                Passage.paper_id == paper_id, Passage.page_number == item.page_number
            )
        ).all()
        if len(pages) != 1 or pages[0].source_id != item.source_id:
            raise HTTPException(422, "Source must identify one stored page in this paper.")
        page = pages[0]
        if item.end_offset > len(page.text):
            raise HTTPException(422, "Source offsets exceed the stored page text.")
        if previous and (
            item.page_number < previous.page_number
            or (
                item.page_number == previous.page_number and item.start_offset < previous.end_offset
            )
        ):
            raise HTTPException(422, "Sources must be ordered and non-overlapping.")
        text = page.text[item.start_offset : item.end_offset]
        if not text.strip():
            raise HTTPException(422, "Source contains no readable text.")
        validated.append((page, item, text))
        previous = item
    if payload.text != "\n".join(text for _, _, text in validated):
        raise HTTPException(422, "Input text must exactly match the referenced source slices.")
    return validated


def create_record(db, paper_id, payload):
    workflow.require(db, Paper, paper_id)
    key = "audio:" + payload.request_key
    fingerprint = workflow.digest({"paper_id": str(paper_id), **payload.model_dump(mode="json")})
    # Serialize identical request keys across API processes, including first creation.
    lock_key = int.from_bytes(hashlib.sha256(key.encode()).digest()[:8], "big", signed=True)
    db.execute(select(func.pg_advisory_xact_lock(lock_key)))
    old = db.scalar(select(WorkflowJob).where(WorkflowJob.request_key == key))
    if old:
        if old.request_sha256 != fingerprint:
            raise HTTPException(409, "Request key was already used for different audio input.")
        record = db.scalar(select(AudioRecord).where(AudioRecord.job_id == old.job_id))
        if record is None:
            raise HTTPException(409, "Existing audio request has no associated storage record.")
        return record
    sources = validate_sources(db, paper_id, payload)
    if "podcast_script" in payload.generation:
        script = script_response(payload.generation)
        if script.paper_id != str(paper_id) or len(script.sources) != len(sources):
            raise HTTPException(422, "Podcast script does not match this paper and its sources.")
        for ref, (page, item, _) in zip(script.sources, sources):
            if (ref.passage_id != str(page.passage_id)
                or ref.page_number != item.page_number or ref.source_id != item.source_id
                or ref.start_offset != item.start_offset or ref.end_offset != item.end_offset):
                raise HTTPException(422, "Podcast source references do not match the saved slices.")
        try:
            podcast_segments(AudioInput(
                payload.kind, payload.podcast_mode, payload.text,
                [text for _, _, text in sources], payload.generation,
            ))
        except SynthesisError as exc:
            raise HTTPException(422, str(exc)) from exc
    job, _ = workflow.new_job(db, paper_id, "audio", key, fingerprint)
    record = AudioRecord(
        paper_id=paper_id,
        job_id=job.job_id,
        kind=payload.kind,
        podcast_mode=payload.podcast_mode,
        source_kind=payload.source_kind,
        input_text=payload.text,
        input_sha256=sha256(payload.text.encode()),
        generation=payload.generation,
    )
    db.add(record)
    db.flush()
    for position, (page, item, text) in enumerate(sources):
        db.add(
            AudioSource(
                audio_id=record.audio_id,
                paper_id=paper_id,
                passage_id=page.passage_id,
                position=position,
                **item.model_dump(),
                text=text,
                passage_sha256=sha256(page.text.encode()),
            )
        )
    db.flush()
    return record


def validate_audio(data, media_type):
    if not data:
        raise HTTPException(422, "Audio file is empty.")
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "Audio exceeds the 25 MiB storage limit.")
    if media_type == "audio/wav":
        try:
            with wave.open(io.BytesIO(data), "rb") as audio:
                if audio.getnframes() <= 0 or len(audio.readframes(audio.getnframes())) != (
                    audio.getnframes() * audio.getnchannels() * audio.getsampwidth()
                ):
                    raise ValueError("Empty or truncated WAV")
        except (EOFError, wave.Error, ValueError) as exc:
            raise HTTPException(422, "Invalid PCM WAV file.") from exc
    elif media_type == "audio/mpeg":
        if not (
            data.startswith(b"ID3") or (len(data) >= 2 and data[0] == 255 and data[1] & 224 == 224)
        ):
            raise HTTPException(422, "Invalid MP3 header.")
    elif media_type == "audio/ogg":
        if not data.startswith(b"OggS"):
            raise HTTPException(422, "Invalid Ogg header.")
    else:
        raise HTTPException(415, "Supported audio types: audio/wav, audio/mpeg, audio/ogg.")


def validate_transcript_evidence(kind, segments, sources):
    """Require each podcast transcript segment to cite its immutable source snapshot."""
    for segment in segments:
        for position in segment.source_positions:
            if position >= len(sources):
                raise HTTPException(422, "Transcript references an unknown source position.")
        if kind != "podcast":
            continue
        if not segment.evidence:
            raise HTTPException(422, "Every podcast transcript segment requires source evidence.")
        for evidence in segment.evidence:
            position = evidence.source_position
            if position not in segment.source_positions or position >= len(sources):
                raise HTTPException(
                    422, "Transcript evidence references an unrelated source position."
                )
            source = sources[position]
            candidate = {
                "passage_id": str(source.passage_id),
                "page_number": source.page_number,
                "text": source.text,
            }
            if locate_quote(evidence.quote, [candidate], preferred=candidate) is None:
                raise HTTPException(
                    422, "Transcript evidence quote is not present in its source snapshot."
                )


def complete_record(db, audio_id, payload, data, media_type):
    record = workflow.require(db, AudioRecord, audio_id)
    job, state = workflow.job_pair(db, record.job_id)
    if job.job_type != "audio" or job.paper_id != record.paper_id:
        raise HTTPException(409, "Audio record and durable job do not match.")
    # Refresh after acquiring the job lock: another worker may have completed it.
    db.refresh(record)
    fingerprint = workflow.digest(
        {
            **payload.model_dump(mode="json"),
            "audio_sha256": sha256(data),
            "media_type": media_type,
        }
    )
    if workflow.completion_replay(job, state, payload, fingerprint):
        return record
    workflow.owned(db, job, state, payload)
    validate_audio(data, media_type)
    sources = db.scalars(
        select(AudioSource).where(AudioSource.audio_id == audio_id).order_by(AudioSource.position)
    ).all()
    validate_transcript_evidence(record.kind, payload.segments, sources)
    if "podcast_script" in (record.generation or {}):
        request = AudioInput(
            record.kind, record.podcast_mode, record.input_text,
            [source.text for source in sources], record.generation,
        )
        # One voice announces each speaker; two voices do not. Nothing else may differ.
        expected = [podcast_segments(request, announce_speakers=x) for x in (True, False)]
        actual = [segment.model_dump(mode="json", exclude={"start_ms", "end_ms"})
                  for segment in payload.segments]
        if actual not in expected:
            raise HTTPException(422, "Podcast transcript does not match the saved script.")
    for source in sources:
        page = workflow.require(db, Passage, source.passage_id)
        if (
            sha256(page.text.encode()) != source.passage_sha256
            or page.source_id != source.source_id
            or page.page_number != source.page_number
        ):
            raise HTTPException(409, "Source text changed; create a new audio request.")
    if record.kind == "read_aloud" and payload.transcript != record.input_text:
        raise HTTPException(422, "Read-aloud transcript must match its stored input exactly.")
    completed_at = workflow.now(db)
    record.transcript = payload.transcript
    record.segments = [segment.model_dump(mode="json") for segment in payload.segments]
    record.audio_data = data
    record.media_type = media_type
    record.audio_sha256 = sha256(data)
    record.byte_count = len(data)
    record.completed_at = completed_at
    workflow.finish(db, job, state, fingerprint, {"kind": "audio", "audio_id": str(audio_id)})
    db.flush()
    return record
