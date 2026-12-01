from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.concepts.builder import ExtractionError, build_concept_graph
from app.database import get_db
from app.llm.ollama import LLMError, LLMUnavailableError, OllamaClient
from app.services.paper_store import get_stored_paper

router = APIRouter(prefix="/papers", tags=["Concepts"])


def get_model() -> OllamaClient:
    return OllamaClient()


@router.post("/{paper_id}/concept-graph")
def create_concept_graph(
    paper_id: UUID,
    db: Session = Depends(get_db),
    model: OllamaClient = Depends(get_model),
):
    """Build the paper's concept graph with the local model and return it.

    Prototype: runs during the request, so it can take a while on CPU.
    """
    try:
        paper = get_stored_paper(db, paper_id)
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="The database could not be read.") from exc
    if paper is None:
        raise HTTPException(status_code=404, detail="Paper not found.")

    try:
        return build_concept_graph(paper, model)
    except LLMUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (LLMError, ExtractionError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
