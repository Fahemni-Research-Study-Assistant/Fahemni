from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.concepts.builder import ExtractionError, build_concept_graph
from app.concepts.prompt import PromptBudgetError
from app.database import get_db
from app.llm.ollama import LLMConfigError, LLMError, LLMUnavailableError, OllamaClient
from app.services.paper_store import get_stored_paper

router = APIRouter(prefix="/papers", tags=["Concepts"])


def get_model() -> OllamaClient:
    try:
        return OllamaClient()
    except LLMConfigError as exc:
        raise HTTPException(status_code=500, detail=f"Server configuration error: {exc}") from exc


@router.post(
    "/{paper_id}/concept-graph",
    responses={
        404: {"description": "Paper not found"},
        500: {"description": "Model or context settings are invalid"},
        502: {"description": "The model reply could not be turned into a valid graph"},
        503: {"description": "Database or Ollama unavailable, or model not downloaded"},
    },
)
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
    except PromptBudgetError as exc:
        raise HTTPException(status_code=500, detail=f"Server configuration error: {exc}") from exc
    except LLMUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (LLMError, ExtractionError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
