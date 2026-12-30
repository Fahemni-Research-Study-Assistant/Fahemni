"""Grounded podcast-script generation endpoint."""

import os
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.audio_ask import PodcastAnswer, PodcastQuestion, answer_question
from app.audio_models import AudioRecord
from app.audio_podcast import (
    PodcastGenerationError,
    PodcastScriptRequest,
    PodcastScriptResponse,
    PodcastSourceError,
    build_podcast_script,
)
from app.concepts.prompt import PromptBudgetError
from app.database import get_db
from app.llm.ollama import LLMConfigError, LLMError, LLMUnavailableError, OllamaClient
from app.services.paper_store import get_stored_paper

router = APIRouter(prefix="/papers", tags=["Podcast generation"])
questions_router = APIRouter(tags=["Podcast generation"])


def get_podcast_model() -> OllamaClient:
    try:
        temperature = float(os.getenv("PODCAST_TEMPERATURE", "0.2"))
        # Podcast prompts are short. A small context keeps the whole model on a small GPU.
        num_ctx = os.getenv("PODCAST_NUM_CTX") or "4096"
        return OllamaClient(temperature=temperature, num_ctx=num_ctx)
    except (LLMConfigError, ValueError) as exc:
        raise HTTPException(status_code=500, detail="Invalid podcast model configuration.") from exc


@router.post(
    "/{paper_id}/podcast-script",
    response_model=PodcastScriptResponse,
    responses={
        404: {"description": "Paper not found"},
        422: {"description": "No readable source or unsupported context budget"},
        500: {"description": "Invalid model configuration"},
        502: {"description": "The generated script failed structural or evidence validation"},
        503: {"description": "Database or Ollama unavailable"},
    },
)
def generate_podcast_script(
    paper_id: UUID,
    request: PodcastScriptRequest,
    db: Annotated[Session, Depends(get_db)],
    model: Annotated[OllamaClient, Depends(get_podcast_model)],
):
    try:
        paper = get_stored_paper(db, paper_id)
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="The database could not be read.") from exc
    if paper is None:
        raise HTTPException(status_code=404, detail="Paper not found.")
    try:
        return build_podcast_script(paper, request, model)
    except (PromptBudgetError, PodcastSourceError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LLMUnavailableError as exc:
        raise HTTPException(status_code=503, detail="The language model is unavailable.") from exc
    except (LLMError, PodcastGenerationError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@questions_router.post("/audio-records/{audio_id}/ask", response_model=PodcastAnswer)
def ask_the_hosts(
    audio_id: UUID,
    request: PodcastQuestion,
    db: Annotated[Session, Depends(get_db)],
    model: Annotated[OllamaClient, Depends(get_podcast_model)],
):
    """Answer a question about the part of the podcast the listener paused at."""
    try:
        record = db.get(AudioRecord, audio_id)
        paper = get_stored_paper(db, record.paper_id) if record else None
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="The database could not be read.") from exc
    if paper is None:
        raise HTTPException(status_code=404, detail="Recording not found.")
    script = record.generation.get("podcast_script")
    if record.kind != "podcast" or not script:
        raise HTTPException(status_code=409, detail="Questions work only for podcasts.")
    try:
        return answer_question(request, script, record.segments or [], paper["passages"], model)
    except LLMUnavailableError as exc:
        raise HTTPException(status_code=503, detail="The language model is unavailable.") from exc
    except LLMError as exc:
        raise HTTPException(status_code=502, detail="The hosts could not answer. Try again.") from exc


__all__ = ["get_podcast_model", "questions_router", "router"]
