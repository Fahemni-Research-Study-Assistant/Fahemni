"""FastAPI endpoints for grounded research-paper study."""
import logging
from collections.abc import Callable, Iterator
from typing import Annotated, TypeVar
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.llm.ollama import (
    LLMConfigError,
    LLMError,
    LLMUnavailableError,
    OllamaClient,
)
from app.rag.api_schemas import (
    AskRequest,
    BackgroundResponse,
    JargonRequest,
    JargonResponse,
    SectionSummaryRequest,
    SectionSummaryResponse,
    SummaryResponse,
)
from app.rag.citation_validator import CitationValidationError
from app.rag.generation import (
    RAGGenerator,
    StructuredRAGGenerator,
)
from app.rag.pipeline import RAGPipeline
from app.rag.rag_schemas import RAGResponse
from app.services.paper_store import get_stored_paper

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/papers",
    tags=["RAG"],
)

T = TypeVar("T")


def get_pipeline(
    paper_id: UUID,
    db: Annotated[Session, Depends(get_db)],
) -> Iterator[RAGPipeline]:
    """Create an isolated pipeline for the requested paper."""

    try:
        paper = get_stored_paper(db, paper_id)

    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail="The database could not be read.",
        ) from exc

    if paper is None:
        raise HTTPException(
            status_code=404,
            detail="Paper not found.",
        )

    try:
        client = OllamaClient()

    except LLMConfigError as exc:
        raise HTTPException(
            status_code=500,
            detail="Invalid language model configuration.",
        ) from exc

    try:
        generator = RAGGenerator(client)
        structured_generator = StructuredRAGGenerator(client)

        pipeline = RAGPipeline(
            generate=generator,
            model_name=generator.model_name,
            structured_generate=structured_generator,
        )

        try:
            pipeline.load_paper(paper)

        except ValueError as exc:
            raise HTTPException(
                status_code=422,
                detail="The paper contains no usable searchable text.",
            ) from exc

        except (OSError, RuntimeError) as exc:
            raise HTTPException(
                status_code=503,
                detail="The retrieval model is unavailable.",
            ) from exc

        yield pipeline

    finally:
        client.client.close()


def execute_feature(operation: Callable[[], T]) -> T:
    """Convert inference failures into consistent HTTP errors."""

    try:
        return operation()

    except LLMUnavailableError as exc:
        logger.warning("RAG language model unavailable.")

        raise HTTPException(
            status_code=503,
            detail="The language model is unavailable.",
        ) from exc

    except CitationValidationError as exc:
        logger.warning("RAG citation validation failed.")

        raise HTTPException(
            status_code=502,
            detail="Generated citations could not be validated.",
        ) from exc

    except (LLMError, RuntimeError, ValueError) as exc:
        logger.warning(
            "RAG generation failed: %s",
            type(exc).__name__,
        )

        raise HTTPException(
            status_code=502,
            detail="A valid grounded response could not be generated.",
        ) from exc


@router.post(
    "/{paper_id}/ask",
    response_model=RAGResponse,
)
def ask_paper(
    request: AskRequest,
    pipeline: Annotated[RAGPipeline, Depends(get_pipeline)],
):
    """Answer questions using evidence from the paper."""

    return execute_feature(
        lambda: pipeline.ask(
            request.question,
            request.top_k,
        )
    )


@router.post(
    "/{paper_id}/summary",
    response_model=SummaryResponse,
)
def summarize_paper(
    pipeline: Annotated[RAGPipeline, Depends(get_pipeline)],
):
    """Generate a grounded full-paper summary."""

    return execute_feature(pipeline.summarize_paper)


@router.post(
    "/{paper_id}/section-summary",
    response_model=SectionSummaryResponse,
)
def summarize_section(
    request: SectionSummaryRequest,
    pipeline: Annotated[RAGPipeline, Depends(get_pipeline)],
):
    """Summarize a detected paper section."""

    sections = {
        passage.section_title.casefold()
        for passage in pipeline.passages
        if passage.section_title
    }

    if request.section_title.casefold() not in sections:
        raise HTTPException(
            status_code=404,
            detail="Section not found.",
        )

    return execute_feature(
        lambda: pipeline.summarize_section(
            request.section_title,
        )
    )


@router.post(
    "/{paper_id}/jargon/explain",
    response_model=JargonResponse,
)
def explain_jargon(
    request: JargonRequest,
    pipeline: Annotated[RAGPipeline, Depends(get_pipeline)],
):
    """Explain academic terminology using paper evidence."""

    return execute_feature(
        lambda: pipeline.explain_jargon(
            request.term,
            request.top_k,
        )
    )


@router.post(
    "/{paper_id}/background",
    response_model=BackgroundResponse,
)
def explain_background(
    request: JargonRequest,
    pipeline: Annotated[RAGPipeline, Depends(get_pipeline)],
):
    """Distinguish paper evidence from general knowledge."""

    return execute_feature(
        lambda: pipeline.explain_background(
            request.term,
            request.top_k,
        )
    )