"""Paper-independent study questions; answers are not paper-grounded."""

import logging
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.llm.chat_model import ChatModel
from app.llm.ollama import LLMConfigError, LLMError, LLMUnavailableError
from app.paper_chat import MATH, MATH_STYLE, is_english

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/study", tags=["General study"])


class GeneralStudyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=2000)


class GeneralStudyResponse(BaseModel):
    mode: Literal["general_knowledge"] = "general_knowledge"
    answer: str = Field(min_length=1)
    citations: list = Field(default_factory=list, max_length=0)
    model_name: str


IN_ARABIC = " Answer in clear, simple Arabic, in Arabic letters; keep technical terms in Latin letters."
SYSTEM_PROMPT = (
    "You are Fahemni, a general study assistant. Answer the question clearly and accurately. "
    "You have no paper, retrieval results, or verified references in this mode. "
    "Do not claim to cite a paper or invent page numbers, quotes, DOIs, or source references. "
    "You have no internet, so say so when a question needs recent news. You understand Franco, which is "
    "Egyptian Arabic in Latin letters. If uncertain, say so."
)


@router.post("/ask", response_model=GeneralStudyResponse)
def ask_general_study(request: GeneralStudyRequest) -> GeneralStudyResponse:
    """Answer a question without accessing papers, PostgreSQL, or FAISS."""
    try:
        llm = ChatModel()
    except LLMConfigError as exc:
        raise HTTPException(500, "Invalid language model configuration.") from exc

    try:
        system = SYSTEM_PROMPT if is_english(request.question) else SYSTEM_PROMPT + IN_ARABIC
        system += MATH_STYLE if MATH.search(request.question) else " Write plain text without Markdown."
        answer = llm.chat_text(system, request.question, num_predict=700)
        return GeneralStudyResponse(answer=answer, model_name=llm.model_name)
    except LLMUnavailableError as exc:
        logger.warning("General study model unavailable")
        raise HTTPException(503, "The language model is unavailable.") from exc
    except (LLMError, ValueError) as exc:
        logger.warning("General study response rejected: %s", type(exc).__name__)
        raise HTTPException(502, "A valid general study response could not be generated.") from exc
    finally:
        llm.client.close()
