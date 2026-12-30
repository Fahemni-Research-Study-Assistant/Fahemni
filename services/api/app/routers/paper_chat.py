"""Chat about one stored paper."""

from collections.abc import Iterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.llm.chat_model import ChatModel
from app.llm.ollama import LLMConfigError, LLMError, LLMUnavailableError
from app.paper_chat import ChatAnswer, ChatRequest, chat
from app.services.paper_store import get_stored_paper

router = APIRouter(prefix="/papers", tags=["Paper chat"])


def get_chat_model() -> Iterator[ChatModel]:
    try:
        model = ChatModel()
    except LLMConfigError as exc:
        raise HTTPException(500, "Invalid language model configuration.") from exc
    try:
        yield model
    finally:
        model.client.close()


@router.post("/{paper_id}/chat", response_model=ChatAnswer)
def chat_about_paper(
    paper_id: UUID,
    request: ChatRequest,
    db: Annotated[Session, Depends(get_db)],
    model: Annotated[ChatModel, Depends(get_chat_model)],
):
    """Answers from the paper with its pages, or from general knowledge, marked as such."""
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
