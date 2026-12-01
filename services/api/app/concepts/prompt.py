"""Concept extraction prompt and the reply format the model must follow."""

import os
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
    explanation: str
    explanation_origin: Literal["paper", "additional_background"]
    relevance: str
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


def prompt_char_budget(num_ctx: int | None) -> int:
    """How much paper text fits in the model's context.

    CONCEPT_MAX_PROMPT_CHARS overrides it; otherwise it is derived from num_ctx,
    so the paper text, instructions and reply never exceed what the model can see.
    """
    override = os.getenv("CONCEPT_MAX_PROMPT_CHARS")
    if override:
        return int(override)
    if not num_ctx:
        return 8000
    return max(int((num_ctx - RESERVED_TOKENS) * CHARS_PER_TOKEN), 2000)


def build_user_prompt(
    passages: list[dict], limit: int | None = None
) -> tuple[str, dict[str, dict]]:
    """Format non-empty passages until the character budget runs out.

    Passages are labelled P1, P2, ... because small models copy long IDs badly.
    Returns the prompt and {label: passage} for the passages that were included.
    Long papers are truncated (known limitation until retrieval picks the best passages).
    """
    if limit is None:
        limit = prompt_char_budget(None)
    blocks: list[str] = []
    included: dict[str, dict] = {}
    used = 0
    for passage in passages:
        text = passage["text"].strip()
        if not text:
            continue
        label = f"P{len(included) + 1}"
        block = f"[passage_id={label} page={passage['page_number']}]\n{text}"
        if included and used + len(block) > limit:
            break
        blocks.append(block[:limit])
        included[label] = passage
        used += len(block)
    return "Passages:\n\n" + "\n\n".join(blocks), included
