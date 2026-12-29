"""Paper-independent study questions; answers are not paper-grounded."""

import logging
import os
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.llm.ollama import LLMConfigError, LLMError, LLMUnavailableError, OllamaClient

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/study", tags=["General study"])


class GeneralStudyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=2000)


class ModelAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    answer: str = Field(min_length=1)


class GeneralStudyResponse(BaseModel):
    mode: Literal["general_knowledge"] = "general_knowledge"
    answer: str = Field(min_length=1)
    citations: list = Field(default_factory=list, max_length=0)
    model_name: str


ANSWER_SCHEMA = ModelAnswer.model_json_schema()
SYSTEM_PROMPT = (
    "You are Fahemni, a general study assistant. Answer the question clearly and accurately. "
    "You have no paper, retrieval results, or verified references in this mode. "
    "Do not claim to cite a paper or invent page numbers, quotes, DOIs, or source references. "
    "If uncertain, say so. Respond with JSON containing only the answer field."
)


@router.post("/ask", response_model=GeneralStudyResponse)
def ask_general_study(request: GeneralStudyRequest) -> GeneralStudyResponse:
    """Answer a question without accessing papers, PostgreSQL, or FAISS."""
    try:
        # A small context keeps the whole model on a small GPU, as in the paper chat.
        llm = OllamaClient(num_ctx=os.getenv("CHAT_NUM_CTX") or "4096")
    except LLMConfigError as exc:
        raise HTTPException(500, "Invalid language model configuration.") from exc

    try:
        payload = llm.chat_json(SYSTEM_PROMPT, request.question, ANSWER_SCHEMA)
        reply = ModelAnswer.model_validate(payload)
        answer = reply.answer.strip()
        if not answer:
            raise ValueError("Empty model answer")
        return GeneralStudyResponse(answer=answer, model_name=llm.model_name)
    except LLMUnavailableError as exc:
        logger.warning("General study model unavailable")
        raise HTTPException(503, "The language model is unavailable.") from exc
    except (LLMError, ValueError, ValidationError, TypeError) as exc:
        logger.warning("General study response rejected: %s", type(exc).__name__)
        raise HTTPException(502, "A valid general study response could not be generated.") from exc
    finally:
        llm.client.close()
