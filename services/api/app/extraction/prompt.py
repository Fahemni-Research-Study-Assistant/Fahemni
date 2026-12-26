"""Custom-field extraction prompt and the reply format the model must follow.

The user's requested fields (field_id + description) come from the batch. The
model answers like a comparison table:

    {"experiments": [{field_id: answer, ...}, ...],   # one row per reported result
     "paper":       {field_id: answer, ...}}     # values that describe the whole paper

The JSON schema sent to Ollama is built from the batch's own field IDs, so the
model can only use requested fields and is pushed to fill one row per result.
parse_reply flattens this into DraftField items; row N becomes `exp<N>.<field_id>`.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

PROMPT_VERSION = "extraction-v6"

# Do not put a "not_reported" answer in the example. Qwen 3B copies it: with "optimizer:
# not_reported" there, it missed the optimizer in every paper of a 50-paper batch, and with
# another field it left out whole results.
SYSTEM_PROMPT = """You extract information from ONE research paper for a comparison table.
You receive passages labelled like [passage_id=P1 page=1] and a list of fields.

Reply with two parts, in this order:
- "experiments": one row per result the paper reports. If the paper reports three
  results (for example three accuracies), return three rows. Each row repeats its own
  model, dataset and result, so every result stays linked to its own model and dataset.
  A paper may word a result in its own way; look for the numbers it reports.
  If the paper reports no results, return an empty experiments list.
- "paper": fields that have ONE value for the whole paper (for example the task).
Put each field either in the experiment rows or in "paper", not both. Every field in
the list that is not in the rows must be answered in "paper".

Each answer has a status:
- "reported": the paper states it. Give value and evidence. The value is only the name
  or number, exactly as written in the paper and without settings or explanations:
  "AdamW", not "AdamW with weight decay 0.01". Evidence is a passage_id (P1, P2, ...)
  plus a quote copied EXACTLY from that passage (at most 30 words). The quote must
  contain the value. In an experiment row, quote the sentence that reports the result.
- "not_reported": the paper does not state it. Give a short reason, no value.
- "not_applicable": the field does not apply to this paper. Give a reason.
- "needs_review": the paper is unclear or contradicts itself. Give a reason.

ONE value per answer: never join several models, datasets or numbers with "and" or
commas; use separate experiment rows instead. Never invent values or quotes.
Reply with JSON only.

Example reply for a DIFFERENT paper that reports three results (format only; do not copy):
{"experiments": [
   {"model": {"status": "reported", "value": "ResNet-18",
              "evidence": [{"passage_id": "P3", "quote": "ResNet-18 reaches 91.2% on CIFAR-10"}]},
    "dataset": {"status": "reported", "value": "CIFAR-10",
                "evidence": [{"passage_id": "P3", "quote": "ResNet-18 reaches 91.2% on CIFAR-10"}]},
    "accuracy": {"status": "reported", "value": "91.2%",
                 "evidence": [{"passage_id": "P3", "quote": "ResNet-18 reaches 91.2% on CIFAR-10"}]}},
   {"model": {"status": "reported", "value": "ViT-Tiny",
              "evidence": [{"passage_id": "P3", "quote": "ViT-Tiny reaches 88.4% on CIFAR-10"}]},
    "dataset": {"status": "reported", "value": "CIFAR-10",
                "evidence": [{"passage_id": "P3", "quote": "ViT-Tiny reaches 88.4% on CIFAR-10"}]},
    "accuracy": {"status": "reported", "value": "88.4%",
                 "evidence": [{"passage_id": "P3", "quote": "ViT-Tiny reaches 88.4% on CIFAR-10"}]}},
   {"model": {"status": "reported", "value": "ViT-Tiny",
              "evidence": [{"passage_id": "P4", "quote": "On SVHN, ViT-Tiny reaches 93.7%"}]},
    "dataset": {"status": "reported", "value": "SVHN",
                "evidence": [{"passage_id": "P4", "quote": "On SVHN, ViT-Tiny reaches 93.7%"}]},
    "accuracy": {"status": "reported", "value": "93.7%",
                 "evidence": [{"passage_id": "P4", "quote": "On SVHN, ViT-Tiny reaches 93.7%"}]}}],
 "paper": {
   "task": {"status": "reported", "value": "Image classification",
            "evidence": [{"passage_id": "P1", "quote": "We study image classification"}]},
   "optimizer": {"status": "reported", "value": "LAMB",
                 "evidence": [{"passage_id": "P2", "quote": "Both networks are trained with LAMB"}]}}}"""

Status = Literal["reported", "not_reported", "not_applicable", "needs_review"]


class DraftEvidence(BaseModel):
    model_config = ConfigDict(extra="ignore")
    passage_id: str
    quote: str


class DraftAnswer(BaseModel):
    model_config = ConfigDict(extra="ignore")
    status: Status
    value: str | None = None
    reason: str | None = None
    evidence: list[DraftEvidence] = Field(default_factory=list)


class DraftField(DraftAnswer):
    """One answer after flattening: experiment 0 = paper-level."""

    field_id: str
    experiment: int = 0


def reply_schema(field_ids: list[str]) -> dict:
    """JSON schema for Ollama, with the batch's field IDs as the only allowed keys."""
    answer = DraftAnswer.model_json_schema()
    definitions = answer.pop("$defs", {})
    row = {
        "type": "object",
        "properties": {field_id: {"$ref": "#/$defs/Answer"} for field_id in field_ids},
        "additionalProperties": False,
    }
    return {
        "type": "object",
        # The model writes the parts in this order. Rows come first: asked for the paper
        # part first, Qwen 3B may write "accuracy: not_reported" there and repeat it in
        # every row, although the results are in the text.
        "properties": {"experiments": {"type": "array", "items": row}, "paper": row},
        "required": ["experiments", "paper"],
        "$defs": {**definitions, "Answer": answer},
    }


class ReplyFormatError(ValueError):
    """The reply is not an object with paper and experiments parts."""


def build_field_list(requested: list[dict]) -> str:
    """The user's fields, written for the model (descriptions are instructions)."""
    lines = [f'- "{item["field_id"]}": {item["description"]}' for item in requested]
    return "Fields to extract:\n" + "\n".join(lines)


def _answers(part: Any, experiment: int, drafts: list, warnings: list) -> None:
    where = "paper" if experiment == 0 else f"experiment {experiment}"
    if not isinstance(part, dict):
        warnings.append(f"Dropped {where}: not an object.")
        return
    for field_id, answer in part.items():
        try:
            drafts.append(DraftField.model_validate(
                {**(answer if isinstance(answer, dict) else {"status": None}),
                 "field_id": field_id, "experiment": experiment}))
        except ValidationError as exc:
            problems = sorted({str(e["loc"][0]) for e in exc.errors() if e["loc"]}) or ["format"]
            warnings.append(f"Dropped '{field_id}' in {where}: invalid {', '.join(problems)}.")


def parse_reply(raw: Any) -> tuple[list[DraftField], list[str]]:
    """Flatten paper + experiment rows into DraftField items; bad items become warnings."""
    if not isinstance(raw, dict) or ("paper" not in raw and "experiments" not in raw):
        raise ReplyFormatError("The model reply has no paper or experiments part.")
    drafts: list[DraftField] = []
    warnings: list[str] = []
    _answers(raw.get("paper") or {}, 0, drafts, warnings)
    rows = raw.get("experiments") or []
    if not isinstance(rows, list):
        warnings.append("Dropped experiments: not a list.")
        rows = []
    for number, row in enumerate(rows, start=1):
        _answers(row, number, drafts, warnings)
    return drafts, warnings
