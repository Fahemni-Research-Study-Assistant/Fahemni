"""Concept extraction prompt and the reply format the model must follow."""

import os
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PROMPT_VERSION = "concepts-v2"

SYSTEM_PROMPT = """You help a student understand a research paper.
You receive passages from ONE paper, each labelled like [passage_id=P1 page=1].
Identify the key concepts a student must understand to follow the paper, and
which concepts must be learned before others.

Rules:
- Return between 3 and 12 concepts.
- Concepts are ideas from the paper's subject. Never use words from these
  instructions or the JSON field names (such as "prerequisite" or "relevance") as concepts.
- Every concept needs at least one evidence item: passage_id is the label (P1, P2, ...)
  and the quote must be copied EXACTLY from that passage (at most 25 words).
  Never invent quotes.
- explanation_origin is "paper" when the paper itself explains the concept, and
  "additional_background" when your explanation adds knowledge the paper assumes.
- importance: 5 = central to the paper's contribution, 1 = minor background.
- relevance: one sentence on why this concept matters for THIS paper.
- prerequisites: "prerequisite" must be understood before "dependent". Use the exact
  concept names from your concepts list. Do not create circular prerequisites.
- Reply with JSON only."""


class DraftEvidence(BaseModel):
    model_config = ConfigDict(extra="ignore")
    passage_id: str
    quote: str


class DraftConcept(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str
    # minLength is sent to Ollama; empty values that still get through are
    # dropped by the builder with a warning, never passed to the final schema.
    explanation: str = Field(json_schema_extra={"minLength": 1})
    explanation_origin: Literal["paper", "additional_background"]
    relevance: str = Field(json_schema_extra={"minLength": 1})
    importance: int = 3  # 1-5; out-of-range values are clamped when scoring
    # minItems is sent to Ollama, which then cannot return a concept without a
    # quote. Not enforced here: ungrounded concepts are dropped with a warning.
    evidence: list[DraftEvidence] = Field(json_schema_extra={"minItems": 1})


class DraftPrerequisite(BaseModel):
    model_config = ConfigDict(extra="ignore")
    prerequisite: str
    dependent: str


class DraftReply(BaseModel):
    """The model's raw answer, before it is checked against the paper."""

    model_config = ConfigDict(extra="ignore")
    concepts: list[DraftConcept]
    prerequisites: list[DraftPrerequisite] = Field(default_factory=list)


REPLY_SCHEMA = DraftReply.model_json_schema()


# Measured on an English paper with qwen2.5:3b: about 3.9 characters per token.
# 3.5 leaves a safety margin for text with more numbers or symbols.
CHARS_PER_TOKEN = 3.5
# Tokens kept free for the system prompt (~300) and the JSON reply.
RESERVED_TOKENS = 3000
# Below this much paper text, a concept graph is not meaningful.
MIN_TEXT_TOKENS = 500
MIN_NUM_CTX = RESERVED_TOKENS + MIN_TEXT_TOKENS
MIN_PROMPT_CHARS = int(MIN_TEXT_TOKENS * CHARS_PER_TOKEN)
# Budget used when the model does not report its context size.
DEFAULT_PROMPT_CHARS = 8000
# A partly fitting passage is only cut if at least this much of it fits.
MIN_PARTIAL_CHARS = 200


class PromptBudgetError(ValueError):
    """The configured context or text budget cannot work."""


def prompt_char_budget(num_ctx: int | None) -> int:
    """How many characters of paper text fit in the model's context.

    Derived from num_ctx: (num_ctx - RESERVED_TOKENS) * CHARS_PER_TOKEN.
    CONCEPT_MAX_PROMPT_CHARS can lower it, never raise it past what the context holds.
    Raises PromptBudgetError for settings that cannot work.
    """
    if num_ctx is not None and num_ctx < MIN_NUM_CTX:
        raise PromptBudgetError(
            f"OLLAMA_NUM_CTX={num_ctx} is too small: at least {MIN_NUM_CTX} tokens are needed "
            f"({RESERVED_TOKENS} for instructions and the reply + {MIN_TEXT_TOKENS} for paper text)."
        )
    maximum = (
        int((num_ctx - RESERVED_TOKENS) * CHARS_PER_TOKEN) if num_ctx else None
    )

    override = os.getenv("CONCEPT_MAX_PROMPT_CHARS", "").strip()
    if not override:
        return maximum if maximum is not None else DEFAULT_PROMPT_CHARS
    try:
        budget = int(override)
    except ValueError:
        raise PromptBudgetError(
            f"CONCEPT_MAX_PROMPT_CHARS={override!r} is not a whole number."
        ) from None
    if budget < MIN_PROMPT_CHARS:
        raise PromptBudgetError(
            f"CONCEPT_MAX_PROMPT_CHARS={budget} is too small: use at least {MIN_PROMPT_CHARS}."
        )
    if maximum is not None and budget > maximum:
        raise PromptBudgetError(
            f"CONCEPT_MAX_PROMPT_CHARS={budget} does not fit OLLAMA_NUM_CTX={num_ctx}: "
            f"the most that fits is {maximum}. Lower it or raise OLLAMA_NUM_CTX."
        )
    return budget


@dataclass
class PromptInput:
    """Exactly what is sent to the model.

    `passages` maps each label (P1, P2, ...) to a copy of the passage whose `text`
    is the text that was actually sent, so quotes are only checked against that.
    """

    prompt: str
    passages: dict[str, dict]
    truncated: list[tuple[int, int, int]] = field(default_factory=list)  # (page, sent, total)
    skipped: int = 0


def _cut(text: str, room: int) -> str:
    """Cut text to at most `room` characters, at a word boundary when possible."""
    if len(text) <= room:
        return text
    cut = text[:room]
    space = cut.rfind(" ")
    return cut[:space] if space > room // 2 else cut


def build_user_prompt(passages: list[dict], limit: int) -> PromptInput:
    """Label non-empty passages P1, P2, ... and add them until `limit` characters.

    Short labels are used because small models copy long IDs badly. A passage that
    only partly fits is cut (and reported in `truncated`); later passages are skipped.
    """
    blocks: list[str] = []
    result = PromptInput(prompt="", passages={})
    used = 0
    candidates = [p for p in passages if p["text"].strip()]

    for position, passage in enumerate(candidates):
        text = passage["text"].strip()
        label = f"P{len(result.passages) + 1}"
        header = f"[passage_id={label} page={passage['page_number']}]\n"
        separator = 2 if blocks else 0
        room = limit - used - separator - len(header)
        partial = room < len(text)
        if partial and room < MIN_PARTIAL_CHARS:
            result.skipped = len(candidates) - position
            break
        sent = _cut(text, room) if partial else text
        if partial:
            result.truncated.append((passage["page_number"], len(sent), len(text)))
        blocks.append(header + sent)
        result.passages[label] = {**passage, "text": sent}
        used += separator + len(header) + len(sent)
        if partial:
            result.skipped = len(candidates) - position - 1
            break

    result.prompt = "Passages:\n\n" + "\n\n".join(blocks)
    return result
