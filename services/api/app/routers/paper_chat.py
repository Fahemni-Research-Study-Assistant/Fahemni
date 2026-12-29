"""Chat about one stored paper."""

import os
from collections.abc import Iterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.audio_ask import PodcastAnswer
from app.database import get_db
from app.llm.ollama import LLMConfigError, LLMError, LLMUnavailableError, OllamaClient
from app.paper_chat import ChatRequest, chat
from app.services.paper_store import get_stored_paper

router = APIRouter(prefix="/papers", tags=["Paper chat"])


def get_chat_model() -> Iterator[OllamaClient]:
    try:
        # A small context keeps the whole model on a small GPU, so answers take seconds.
        model = OllamaClient(num_ctx=os.getenv("CHAT_NUM_CTX") or "4096")
    except LLMConfigError as exc:
        raise HTTPException(500, "Invalid language model configuration.") from exc
    try:
        yield model
    finally:
        model.client.close()


@router.post("/{paper_id}/chat", response_model=PodcastAnswer)
def chat_about_paper(
    paper_id: UUID,
    request: ChatRequest,
    db: Annotated[Session, Depends(get_db)],
    model: Annotated[OllamaClient, Depends(get_chat_model)],
):
    """Summaries and answers from the paper, each with the sentences and pages behind it."""
    try:
        paper = get_stored_paper(db, paper_id)
    except SQLAlchemyError as exc:
        raise HTTPException(503, "The database could not be read.") from exc
    if paper is None:
        raise HTTPException(404, "Paper not found.")
    try:
        return chat(request, paper["passages"], model)
    except LLMUnavailableError as exc:
        raise HTTPException(503, "The language model is unavailable.") from exc
    except LLMError as exc:
        raise HTTPException(502, "A valid answer could not be generated.") from exc
