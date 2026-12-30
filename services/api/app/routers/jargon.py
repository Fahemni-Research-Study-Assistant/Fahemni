"""Explains the difficult terms of a paper with AI and saves them as study records."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.jargon import MAX_TERM_LENGTH, clean_term, explain_terms, find_terms, same_term
from app.llm.chat_model import ChatModel
from app.llm.ollama import LLMError, LLMUnavailableError
from app.routers.paper_chat import get_chat_model
from app.routers.study import StudyDB, write_source_record
from app.services import study_store as store
from app.services.paper_store import get_stored_paper
from app.study_models import JargonEntry
from app.study_schemas import JargonRead, JargonWrite

router = APIRouter(prefix="/papers/{paper_id}", tags=["Jargon"])


class ExplainTermsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    term: str | None = Field(default=None, max_length=2000)
    """One term to explain; without it the model chooses the important terms of the paper."""


@router.post("/jargon/generate", response_model=list[JargonRead])
def generate_jargon(
    paper_id: UUID,
    request: ExplainTermsRequest,
    db: StudyDB,
    model: Annotated[ChatModel, Depends(get_chat_model)],
):
    """The new entries; a term that is already saved is returned as it is, without asking the model."""
    paper = get_stored_paper(db, paper_id)
    if paper is None:
        raise HTTPException(404, "Paper not found.")
    saved = store.records(db, JargonEntry, paper_id, limit=500)
    term = clean_term(request.term) if request.term is not None else None
    if term is not None:
        if not any(c.isalpha() for c in term) or len(term) > MAX_TERM_LENGTH or len(term.split()) > 8:
            raise HTTPException(422, "Select one term of at most eight words.")
        if existing := next((x for x in saved if same_term(x.term, term)), None):
            return [store.source_record(db, existing)]
    passages, known = paper["passages"], [x.term for x in saved]
    db.rollback()  # The model needs up to a minute; do not keep a transaction open meanwhile.
    try:
        terms = [term] if term is not None else find_terms(passages, model, known)
        explained = explain_terms(terms, passages, model) if terms else []
    except LLMUnavailableError as exc:
        raise HTTPException(503, "The language model is unavailable.") from exc
    except LLMError as exc:
        raise HTTPException(502, "The terms could not be explained.") from exc
    if terms and not explained:
        raise HTTPException(502, "The terms could not be explained.")
    # Another request may have saved the same term meanwhile.
    known = [x.term for x in store.records(db, JargonEntry, paper_id, limit=500)]
    return [
        write_source_record(db, paper_id, JargonWrite(
            term=x.term, definition=x.definition, explanation_origin=x.origin,
            passage_id=x.passage_id, page_number=x.page_number, quote=x.quote,
        ), JargonEntry)
        for x in explained if not any(same_term(x.term, other) for other in known)
    ]
