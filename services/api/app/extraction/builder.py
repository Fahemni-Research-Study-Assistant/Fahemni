"""Turn one paper + the batch's requested fields into a saveable extraction.

The model's reply is a draft. This module makes it safe to store:
- each quote is located in the text that was sent to the model (concepts/grounding.py)
  and replaced by the paper's own words, page and real passage UUID;
- a reported value must appear in its quotes, otherwise it becomes needs_review;
- experiment numbers are renumbered 1, 2, 3... and become `exp<N>.<field_id>`;
- unrequested fields, malformed items and duplicates are dropped;
- every requested field gets an answer: missing ones become needs_review.
Everything changed or dropped is listed in `warnings`.

The output matches Salma's ExtractionWrite contract (schema 1.0 + model/prompt_version)
and passes workflow_store.validate_requested_output.
"""

import re
from typing import Protocol

from app.concepts.grounding import locate_quote, normalize
from app.concepts.prompt import build_user_prompt, prompt_char_budget
from app.extraction.evidence import NUMERIC_VALUE, select_evidence
from app.extraction.prompt import (
    PROMPT_VERSION,
    SYSTEM_PROMPT,
    DraftField,
    ReplyFormatError,
    build_field_list,
    parse_reply,
    reply_schema,
)

# All fields of a paper go into ONE model call. Experiment numbers only mean
# something inside one reply, so splitting the fields over several calls could
# link a result to the wrong model or dataset. Larger requests are rejected.
MAX_FIELDS = 8
MAX_VALUE_CHARS = 500
MIN_VALUE_TOKEN_SHARE = 0.8
NO_ANSWER = "The model did not return this field; please review the paper."


class ExtractionError(RuntimeError):
    """No usable extraction could be built (bad reply, no text)."""


def field_limit_problem(requested: list[dict]) -> str | None:
    """Why this field list is not supported, or None if it is."""
    if len(requested) <= MAX_FIELDS:
        return None
    return (
        f"{len(requested)} fields were requested, but at most {MAX_FIELDS} are supported "
        "per batch, so that results stay linked to their own experiment. "
        "Create a new batch with fewer fields."
    )


class JSONModel(Protocol):
    model_name: str

    def chat_json(self, system: str, user: str, schema: dict) -> dict: ...


EXPERIMENT_ID = re.compile(r"exp([1-9]\d*)\.(.+)")


def role_of(field_id: str) -> str:
    """'exp2.model' -> 'model'; plain IDs are returned unchanged (same rule as storage)."""
    match = EXPERIMENT_ID.fullmatch(field_id)
    return match.group(2) if match else field_id


def _tokens(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", normalize(text)[0])


def value_in_quotes(value: str, quotes: list[str]) -> bool:
    """True if the value (or nearly all its words/numbers) appears in the quotes."""
    # Numeric claims must match complete values, not suffixes or fuzzy tokens.
    def numeric_values(text: str) -> set[str]:
        return {re.sub(r"\s+(?=[%‰]$)", "", n) for n in NUMERIC_VALUE.findall(text)}

    numbers = numeric_values(value)
    if numbers:
        available = {n for quote in quotes for n in numeric_values(quote)}
        if any(n not in available for n in numbers):
            return False
    flat_value = normalize(value)[0]
    flat_quotes = " ".join(normalize(q)[0] for q in quotes)
    if flat_value and flat_value in flat_quotes:
        return True
    wanted = _tokens(value)
    if not wanted:
        return False
    present = set(_tokens(" ".join(quotes)))
    return sum(token in present for token in wanted) / len(wanted) >= MIN_VALUE_TOKEN_SHARE


def _ground_evidence(draft: DraftField, by_label: dict, searchable: list, paper_id: str):
    evidence, missing = [], 0
    for item in draft.evidence:
        cited = by_label.get(item.passage_id.strip().strip("[]").casefold())
        found = locate_quote(item.quote, searchable, preferred=cited)
        if found is None:
            missing += 1
            continue
        passage, quote = found
        # Grounding may match a substring inside a decimal. Reject such excerpts.
        source = re.sub(r"\s+", " ", passage["text"]).strip()
        spans = [m.span() for m in NUMERIC_VALUE.finditer(source)]
        if not any(
            not any(a < edge < b for a, b in spans for edge in (m.start(), m.end()))
            for m in re.finditer(re.escape(quote), source)
        ):
            missing += 1
            continue
        entry = {"paper_id": paper_id, "passage_id": str(passage["passage_id"]),
                 "page": passage["page_number"], "quote": quote}
        if entry not in evidence:
            evidence.append(entry)
    return evidence, missing


def _finalize(draft: DraftField, output_id: str, evidence: list, missing: int,
              warnings: list[str]) -> dict:
    """Apply the status rules of the storage contract to one field."""
    if missing:
        warnings.append(f"'{output_id}': {missing} quote(s) not found in the paper.")
    reason = (draft.reason or "").strip() or None

    if draft.status != "reported":
        default = {
            "not_reported": "The paper does not report this.",
            "not_applicable": "This field does not apply to the paper.",
            "needs_review": "The model marked this value as unclear.",
        }[draft.status]
        return {"field_id": output_id, "status": draft.status, "reason": reason or default,
                "evidence": evidence}

    value = (draft.value or "").strip()[:MAX_VALUE_CHARS]
    if not value:
        problem = "the model reported it without a value"
    elif not evidence:
        problem = "no supporting quote was found in the paper"
    elif not value_in_quotes(value, [e["quote"] for e in evidence]):
        problem = f"the value '{value}' does not appear in its quotes"
    else:
        return {"field_id": output_id, "status": "reported", "value": value,
                "evidence": evidence}

    warnings.append(f"'{output_id}' needs review: {problem}.")
    return {"field_id": output_id, "status": "needs_review",
            "reason": f"Needs review: {problem}.", "evidence": evidence}


def build_extraction(paper: dict, requested: list[dict],
                     model: JSONModel, *, evidence_mode: str = "retrieval",
                     prompt_variant: str = "grounded", retriever_factory=None
                     ) -> tuple[dict, list[str]]:
    """Extract all `requested` fields from `paper` with one model call.

    Returns (extraction, warnings). More than MAX_FIELDS fields are rejected
    before the model is called.
    """
    paper_id = str(paper["paper_id"])
    passages = [p for p in paper["passages"] if p["text"].strip()]
    if not passages:
        raise ExtractionError("The paper has no extractable text.")
    if not requested:
        raise ExtractionError("No fields were requested.")
    if problem := field_limit_problem(requested):
        raise ExtractionError(problem)

    budget = prompt_char_budget(getattr(model, "num_ctx", None))
    if evidence_mode not in {"baseline", "retrieval"}:
        raise ExtractionError("Unknown evidence mode.")
    if prompt_variant not in {"baseline", "grounded"}:
        raise ExtractionError("Unknown prompt variant.")
    if any(str(p.get("paper_id", paper_id)) != paper_id for p in passages):
        raise ExtractionError("Foreign paper passage in extraction input.")
    partial = False
    if evidence_mode == "retrieval":
        try:
            selection = select_evidence(
                paper, requested, budget, retriever_factory=retriever_factory
            )
        except (ValueError, RuntimeError, OSError, ImportError) as exc:
            raise ExtractionError("Evidence retrieval failed.") from exc
        passages, partial = selection.passages, selection.partial
    sent = build_user_prompt(passages, limit=budget)
    partial = partial or bool(sent.skipped or sent.truncated)
    system = SYSTEM_PROMPT
    version = PROMPT_VERSION
    if partial and prompt_variant == "grounded":
        system += (
            "\nOnly selected excerpts are available. Absence from excerpts does not prove "
            "absence from the paper. Use needs_review when evidence is missing. "
            "Keep model, dataset and result linked only when the excerpts support that link."
        )
        version = "extraction-v4-evidence"
    user = build_field_list(requested) + "\n\n" + sent.prompt
    try:
        schema = reply_schema([item["field_id"] for item in requested])
        drafts, warnings = parse_reply(model.chat_json(system, user, schema))
    except ReplyFormatError as exc:
        raise ExtractionError(str(exc)) from exc

    if partial:
        warnings.append("Only selected paper excerpts were available; absence is not established.")
    for page, kept, total in sent.truncated:
        warnings.append(f"Page {page} was cut to {kept} of {total} characters.")
    if sent.skipped:
        warnings.append(f"{sent.skipped} passage(s) did not fit the model context.")

    by_label = {label.casefold(): p for label, p in sent.passages.items()}
    searchable = list(sent.passages.values())
    wanted = {item["field_id"].strip().casefold(): item["field_id"] for item in requested}

    experiment_numbers: dict[int, int] = {}
    fields: dict[str, dict] = {}
    for draft in drafts:
        role = wanted.get(draft.field_id.strip().casefold())
        if role is None:
            warnings.append(f"Dropped field '{draft.field_id}': it was not requested.")
            continue
        if draft.experiment > 0:
            number = experiment_numbers.setdefault(
                draft.experiment, len(experiment_numbers) + 1
            )
            output_id = f"exp{number}.{role}"
        else:
            output_id = role
        if output_id in fields:
            warnings.append(f"Dropped duplicate answer for '{output_id}'.")
            continue
        evidence, missing = _ground_evidence(draft, by_label, searchable, paper_id)
        if partial and draft.status in {"not_reported", "not_applicable"}:
            draft = draft.model_copy(update={"status": "needs_review", "reason":
                "Selected excerpts do not establish absence from the full paper."})
        fields[output_id] = _finalize(draft, output_id, evidence, missing, warnings)

    # A field answered per experiment must not also have a paper-level answer
    # (small models often add a combined "84.1% and 88.7%" next to the rows).
    per_experiment = {role_of(fid) for fid, f in fields.items()
                      if fid != role_of(fid) and f["status"] == "reported"}
    for role in per_experiment:
        if fields.pop(role, None) is not None:
            warnings.append(f"Dropped paper-level '{role}': it is answered per experiment.")

    answered = {role_of(fid) for fid in fields}
    for item in requested:
        if item["field_id"] not in answered:
            warnings.append(f"'{item['field_id']}': no answer from the model; marked for review.")
            fields[item["field_id"]] = {"field_id": item["field_id"], "status": "needs_review",
                                        "reason": NO_ANSWER, "evidence": []}

    extraction = {
        "schema_version": "1.0",
        "paper_id": paper_id,
        "model": model.model_name,
        "prompt_version": version,
        "fields": list(fields.values()),
    }
    return extraction, list(dict.fromkeys(warnings))
