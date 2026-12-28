"""Turn one paper + the batch's requested fields into a saveable extraction.

The model's reply is a draft. This module makes it safe to store:
- each quote is located in the text that was sent to the model (concepts/grounding.py)
  and replaced by the paper's own words, page and real passage UUID;
- a reported value must appear in its quotes. If the model quoted the wrong sentence,
  the right one is used when the paper leaves no doubt (_repair_quotes); otherwise the
  field becomes needs_review;
- a row whose result sentence names another row's model or dataset becomes needs_review
  (_flag_wrong_links);
- experiment numbers are renumbered 1, 2, 3... and become `exp<N>.<field_id>`;
- a sentence that seems to report a result the model left out gives a warning
  (_warn_missed_results); nothing is added;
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
# Longer "sentences" are tables or lists without full stops: too vague as a quote.
MAX_REPAIR_CHARS = 400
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


def _numbers(text: str) -> set[str]:
    return {re.sub(r"\s+(?=[%‰]$)", "", n) for n in NUMERIC_VALUE.findall(text)}


def value_in_quotes(value: str, quotes: list[str]) -> bool:
    """True if the value (or nearly all its words/numbers) appears in the quotes."""
    # Numeric claims must match complete values, not suffixes or fuzzy tokens.
    numbers = _numbers(value)
    if numbers:
        available = {n for quote in quotes for n in _numbers(quote)}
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
        entry = _entry(passage, quote, paper_id)
        if entry not in evidence:
            evidence.append(entry)
    return evidence, missing


def _sentences(passage: dict) -> list[str]:
    """The passage's sentences, in the paper's own words with single spaces."""
    text = re.sub(r"\s+", " ", passage["text"]).strip()
    return [s for s in re.split(r"(?<=[.!?])\s+(?=[^\Wa-z_])", text) if s]


def _states(value: str, text: str) -> bool:
    """True if `text` contains the whole value: every number, and the words in order.

    Stricter than value_in_quotes, which also accepts most of the words in any order.
    """
    words, wanted = _tokens(text), _tokens(value)
    return value_in_quotes(value, [text]) and any(
        words[i:i + len(wanted)] == wanted for i in range(len(words) - len(wanted) + 1)
    )


def _entry(passage: dict, quote: str, paper_id: str) -> dict:
    return {"paper_id": paper_id, "passage_id": str(passage["passage_id"]),
            "page": passage["page_number"], "quote": quote}


def _is_result(value: str | None) -> bool:
    """A number such as 91.2% or 0.87 (not a name with a digit, such as ResNet-18)."""
    return bool(value) and NUMERIC_VALUE.fullmatch(value.strip()) is not None


def _repair_quotes(items: list[dict], searchable: list, paper_id: str,
                   warnings: list[str]) -> None:
    """Give a value the sentence that states it when the model quoted another one.

    Only where the paper leaves no doubt:
    - a number: exactly one sentence of the paper contains it;
    - a name in an experiment row: a quote of the same row's result contains it, so
      the link between the name and the result is in the paper too;
    - a name for the whole paper: a sentence contains it word for word.
    A name in a row that is only found elsewhere stays unproven: it may belong to
    another result.
    """
    def unproven(item):
        value = (item["draft"].value or "").strip()
        return (item["draft"].status == "reported" and value and not
                value_in_quotes(value, [e["quote"] for e in item["evidence"]]))

    def use(item, entry):
        item["evidence"], item["missing"] = [entry], 0
        warnings.append(f"'{item['output_id']}': the quote did not contain the value; "
                        "replaced by the sentence that does.")

    stated = [(p, s) for p in searchable for s in _sentences(p)
              if len(s) <= MAX_REPAIR_CHARS]
    for item in items:
        if unproven(item) and _is_result(item["draft"].value):
            found = [(p, s) for p, s in stated if _states(item["draft"].value, s)]
            if len(found) == 1:
                use(item, _entry(*found[0], paper_id))
    for item in items:
        if not unproven(item) or _is_result(item["draft"].value):
            continue
        value, row = item["draft"].value, item["draft"].experiment
        if row:
            options = [e for other in items if other["draft"].experiment == row
                       and _is_result(other["draft"].value) and not unproven(other)
                       for e in other["evidence"]]
            options = [e for e in options if _states(value, e["quote"])]
        else:
            options = [_entry(p, s, paper_id) for p, s in stated if _states(value, s)]
        if options:
            use(item, options[0])


def _flag_wrong_links(items: list[dict], fields: dict, searchable: list,
                      warnings: list[str]) -> None:
    """A result sentence that names another row's model means the row is mixed up.

    Example: the row says "logistic regression, 88.7%", but the paper says "TinyBERT
    reaches 88.7%". The name becomes needs_review; it is never corrected by guessing.
    """
    by_id = {str(p["passage_id"]): p for p in searchable}

    def reported(item):
        return fields.get(item["output_id"], {}).get("status") == "reported"

    rows = [i for i in items if i["draft"].experiment and reported(i)]
    for item in [i for i in rows if not _is_result(i["draft"].value)]:
        value, role = item["draft"].value, role_of(item["output_id"])
        others = {o["draft"].value for o in rows if role_of(o["output_id"]) == role} - {value}
        results = [
            s for o in rows
            if o["draft"].experiment == item["draft"].experiment and _is_result(o["draft"].value)
            for e in o["evidence"] for s in _sentences(by_id[e["passage_id"]])
            if e["quote"] in s and _states(o["draft"].value, s)
        ]
        named = sorted(o for o in others if any(_states(o, s) for s in results))
        if named and not any(_states(value, s) for s in results):
            problem = (f"the sentence with this result names '{named[0]}', not '{value}'")
            warnings.append(f"'{item['output_id']}' needs review: {problem}.")
            fields[item["output_id"]] = {
                "field_id": item["output_id"], "status": "needs_review",
                "reason": f"Needs review: {problem}.", "evidence": item["evidence"]}


def _warn_missed_results(fields: dict, searchable: list, warnings: list[str]) -> None:
    """Small models sometimes leave out a whole row. Tell the reviewer where to look.

    A sentence is listed when it names a result field (for example "accuracy") next to
    a percentage or decimal that no answer contains. It may be another paper's result,
    so it is only a warning.
    """
    values = [f["value"] for f in fields.values() if f["status"] == "reported"]
    known = {n for v in values for n in _numbers(v)}
    for role in dict.fromkeys(role_of(fid) for fid in fields):
        answers = [f for fid, f in fields.items() if role_of(fid) == role]
        named = [f["value"] for f in answers if f["status"] == "reported"]
        if any(not _is_result(v) for v in named):
            continue  # a name such as the dataset, not a measured result
        words = _tokens(role.replace("_", " "))
        for passage in searchable:
            for sentence in _sentences(passage):
                new = {n for n in _numbers(sentence) if re.search(r"[.%‰]", n)} - known
                if new and len(sentence) <= MAX_REPAIR_CHARS and set(words) <= set(
                        _tokens(sentence)):
                    # No field name in the text, so a sentence is listed once.
                    warnings.append(f"Page {passage['page_number']} may report a result that "
                                    f"was not extracted: \"{sentence}\"")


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
        version = f"{PROMPT_VERSION}-evidence"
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
    items: list[dict] = []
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
        if any(item["output_id"] == output_id for item in items):
            warnings.append(f"Dropped duplicate answer for '{output_id}'.")
            continue
        evidence, missing = _ground_evidence(draft, by_label, searchable, paper_id)
        if partial and draft.status in {"not_reported", "not_applicable"}:
            draft = draft.model_copy(update={"status": "needs_review", "reason":
                "Selected excerpts do not establish absence from the full paper."})
        items.append({"draft": draft, "output_id": output_id, "evidence": evidence,
                      "missing": missing})

    _repair_quotes(items, searchable, paper_id, warnings)
    fields = {i["output_id"]: _finalize(i["draft"], i["output_id"], i["evidence"],
                                        i["missing"], warnings) for i in items}
    _flag_wrong_links(items, fields, searchable, warnings)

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
    _warn_missed_results(fields, searchable, warnings)

    extraction = {
        "schema_version": "1.0",
        "paper_id": paper_id,
        "model": model.model_name,
        "prompt_version": version,
        "fields": list(fields.values()),
    }
    return extraction, list(dict.fromkeys(warnings))
