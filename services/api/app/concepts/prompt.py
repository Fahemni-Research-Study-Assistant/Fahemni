"""Concept extraction prompt and the reply format the model must follow."""

import os
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

PROMPT_VERSION = "concepts-v4"

SYSTEM_PROMPT = """You help a student understand a research paper.
You receive passages from ONE paper, each labelled like [passage_id=P1 page=1].
Identify the key concepts a student must understand to follow the paper, and
which concepts must be learned before others.

Fields for each concept:
- name: the concept, e.g. "learning rate".
- explanation: one or two plain sentences, in your own words, saying WHAT the concept
  means. Write real sentences. Never put passage labels (P1, P2), page numbers, IDs
  or quotes here.
- explanation_origin: "paper" when the paper itself explains the concept,
  "additional_background" when your explanation adds knowledge the paper assumes.
- relevance: one sentence on why this concept matters for THIS paper.
- importance: 5 = central to the paper's contribution, 1 = minor background.
- evidence: where the paper mentions it. passage_id is the label (P1, P2, ...) and
  quote is copied EXACTLY from that passage (at most 25 words). Never invent quotes.
Prerequisites: a list of links where "prerequisite" must be understood before
"dependent". Use the exact concept names from your concepts list. Add a link for
every concept that builds on another one; most papers have several such links.
Do not create circular prerequisites.

Rules:
- Return between 3 and 12 concepts. Go through the paper from start to end and include
  every idea that it defines, explains or names in a heading, not only the main one.
- Concepts are ideas from the paper's subject. Never use words from these
  instructions or the JSON field names (such as "prerequisite" or "relevance") as concepts.
- Reply with JSON only.

Example reply for a DIFFERENT paper (shows the format only; do not copy it):
{"concepts": [
  {"name": "chlorophyll",
   "explanation": "Chlorophyll is the green pigment in leaves that absorbs light energy.",
   "explanation_origin": "additional_background",
   "relevance": "The paper compares chlorophyll levels in shaded and sunny leaves.",
   "importance": 3,
   "evidence": [{"passage_id": "P1", "quote": "chlorophyll content was measured in each leaf"}]},
  {"name": "photosynthesis",
   "explanation": "Photosynthesis is the process plants use to turn light, water and carbon dioxide into sugar and oxygen.",
   "explanation_origin": "additional_background",
   "relevance": "The paper's experiments measure how fast leaves photosynthesise in shade.",
   "importance": 5,
   "evidence": [{"passage_id": "P2", "quote": "photosynthesis rates fell by half under shade"}]}],
 "prerequisites": [{"prerequisite": "chlorophyll", "dependent": "photosynthesis"}]}"""


# Second question, asked after the concepts are known. In the first reply Qwen 3B names
# good concepts but few links; asked about one concept at a time, it finds more.
LINKS_PROMPT_VERSION = "concept-links-v1"

LINKS_SYSTEM_PROMPT = """You help a student decide in which order to learn concepts.
You receive passages from ONE paper and a list of concepts from that paper.
For EVERY concept in the list, name the other concepts that are needed to understand it
("needs"): the ones the paper uses to define, calculate or explain it.
- Give the direct needs only: if C is explained with B, and B with A, then C needs B.
- If B needs A, then A does not need B.
- Use an empty list for a concept that needs no other concept in the list.
- Use only names from the list. Reply with JSON only.

Example for a DIFFERENT paper with the concepts light, chlorophyll and photosynthesis:
{"light": [], "chlorophyll": ["light"], "photosynthesis": ["chlorophyll", "light"]}"""


def links_schema(names: list[str]) -> dict:
    """One required list per concept, holding only names of other concepts."""
    return {
        "type": "object",
        "properties": {name: {"type": "array", "maxItems": 3, "items": {
            "type": "string", "enum": [other for other in names if other != name]}}
            for name in names},
        "required": names,
        "additionalProperties": False,
    }


def build_links_prompt(names: list[str], paper_text: str) -> str:
    return "Concepts:\n" + "\n".join(f"- {name}" for name in names) + "\n\n" + paper_text


def parse_links(raw, names: list[str]) -> list["DraftPrerequisite"]:
    """{"dependent": ["prerequisite", ...]} -> links. Other keys and values are ignored."""
    if not isinstance(raw, dict) or not any(isinstance(raw.get(n), list) for n in names):
        raise ReplyFormatError("The model reply has no list of needs per concept.")
    return [DraftPrerequisite(prerequisite=need, dependent=name)
            for name in names if isinstance(raw.get(name), list)
            for need in raw[name] if isinstance(need, str) and need in names and need != name]


class DraftEvidence(BaseModel):
    model_config = ConfigDict(extra="ignore")
    passage_id: str
    quote: str


class DraftConcept(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str
    # minLength is sent to Ollama; the builder still checks the text is a real
    # sentence (see builder._text_problem), never trusting the model.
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
    """The full reply format. Used to build REPLY_SCHEMA for Ollama only:
    replies are parsed item by item with parse_reply, so one bad item cannot
    reject the whole answer."""

    model_config = ConfigDict(extra="ignore")
    concepts: list[DraftConcept]
    prerequisites: list[DraftPrerequisite] = Field(default_factory=list)


REPLY_SCHEMA = DraftReply.model_json_schema()


class ReplyFormatError(ValueError):
    """The reply is not an object with a list of concepts."""


def _describe(item, index: int) -> str:
    name = item.get("name") if isinstance(item, dict) else None
    return f"'{name}'" if isinstance(name, str) and name.strip() else f"#{index}"


def parse_reply(raw) -> tuple[list[DraftConcept], list[DraftPrerequisite], list[str]]:
    """Validate each concept and prerequisite on its own.

    Malformed items are skipped with a warning; only a reply that is not an
    object with a "concepts" list is rejected as a whole.
    """
    if not isinstance(raw, dict) or not isinstance(raw.get("concepts"), list):
        raise ReplyFormatError("The model reply has no list of concepts.")

    warnings: list[str] = []
    concepts: list[DraftConcept] = []
    for index, item in enumerate(raw["concepts"], start=1):
        try:
            concepts.append(DraftConcept.model_validate(item))
        except ValidationError as exc:
            fields = sorted({str(e["loc"][0]) for e in exc.errors() if e["loc"]}) or ["format"]
            warnings.append(
                f"Dropped concept {_describe(item, index)}: invalid {', '.join(fields)}."
            )

    prerequisites: list[DraftPrerequisite] = []
    links = raw.get("prerequisites", [])
    if not isinstance(links, list):
        warnings.append("Ignored prerequisites: not a list.")
        links = []
    for index, item in enumerate(links, start=1):
        try:
            prerequisites.append(DraftPrerequisite.model_validate(item))
        except ValidationError:
            warnings.append(f"Dropped prerequisite link #{index}: invalid format.")
    return concepts, prerequisites, warnings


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
