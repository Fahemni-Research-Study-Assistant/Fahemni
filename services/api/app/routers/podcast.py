"""Grounded podcast-script generation endpoint."""

import os
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.audio_podcast import (
    PodcastGenerationError,
    PodcastScriptRequest,
    PodcastScriptResponse,
    build_podcast_script,
)
from app.concepts.prompt import PromptBudgetError
from app.database import get_db
from app.llm.ollama import LLMConfigError, LLMError, LLMUnavailableError, OllamaClient
from app.services.paper_store import get_stored_paper

router = APIRouter(prefix="/papers", tags=["Podcast generation"])


def get_podcast_model() -> OllamaClient:
    try:
        temperature = float(os.getenv("PODCAST_TEMPERATURE", "0.2"))
        return OllamaClient(temperature=temperature)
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
    except PromptBudgetError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LLMUnavailableError as exc:
        raise HTTPException(status_code=503, detail="The language model is unavailable.") from exc
    except (LLMError, PodcastGenerationError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


__all__ = ["get_podcast_model", "router"]
