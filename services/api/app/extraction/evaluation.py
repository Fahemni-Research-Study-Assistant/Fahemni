"""Score an extraction against a hand-labelled answer key: precision, recall, F1 (#23).

Answer key (`GoldExtraction`, files in tests/fixtures/extraction_eval/):
- paper_answers: fields with one value for the whole paper;
- experiments:   one row per reported result, for example model + dataset + accuracy;
- absent:        fields the paper does not report (the right answer is "no value");
- ignored:       fields where careful readers would disagree; never scored.

What is counted: only `reported` values, one per field and experiment.
- correct  the value equals the key's value or an alias, in the same experiment;
- wrong    any other reported value, including a value for an absent field;
- missed   a value in the key that was not reported correctly.
precision = correct / (correct + wrong), recall = correct / (correct + missed). So a
wrong value where a right one exists costs both.

Experiments have no fixed order, so predicted rows are first paired with the key's
rows in the way that gives the most correct values. A right accuracy in the row of
another model is therefore wrong: the link matters, not only the number.

A paper-level answer to a per-experiment field is a claim about every row, and is
scored in every predicted row. A field with one value for the whole paper that is
repeated in several rows is counted once.

`needs_review` is not a value: it counts as missed, and `flagged` says how many of
the missed values the reviewer was at least warned about.
"""

import re
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.extraction.builder import EXPERIMENT_ID

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
ARTICLES = {"a", "an", "the"}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GoldAnswer(_Strict):
    value: Text
    aliases: list[Text] = Field(default_factory=list)
    # "contains" is for free text such as the task: every word of the value or of
    # one alias must be present. Names and numbers must be equal.
    match: Literal["equal", "contains"] = "equal"
    page: Annotated[int, Field(ge=1)]
    evidence: Text  # a quote from the paper that states the value


class GoldExtraction(_Strict):
    schema_version: Literal["1.0"] = "1.0"
    paper: Text  # PDF file name in tests/fixtures
    title: Text
    labelled_by: Text
    labelled_on: Text
    paper_answers: dict[str, GoldAnswer] = Field(default_factory=dict)
    experiments: list[dict[str, GoldAnswer]] = Field(default_factory=list)
    absent: dict[str, Text] = Field(default_factory=dict)  # field -> why
    ignored: dict[str, Text] = Field(default_factory=dict)  # field -> why

    @model_validator(mode="after")
    def check(self):
        groups = [set(self.paper_answers), {f for row in self.experiments for f in row},
                  set(self.absent), set(self.ignored)]
        if sum(map(len, groups)) != len(set().union(*groups)):
            raise ValueError("a field may be in only one part of the answer key")
        if any(not row for row in self.experiments):
            raise ValueError("an experiment row needs at least one value")
        return self

    def field_ids(self) -> set[str]:
        return {*self.paper_answers, *self.absent, *self.ignored,
                *(f for row in self.experiments for f in row)}


def load_gold(path: Path) -> GoldExtraction:
    return GoldExtraction.model_validate_json(Path(path).read_text(encoding="utf-8"))


def value_words(value: str, field_id: str) -> list[str]:
    """'The Review-Sentiment dataset' for field dataset -> ['review', 'sentiment'].

    Numbers stay whole (84.1 is not 8.41). Articles and the field's own name are noise.
    """
    noise = ARTICLES | {field_id.casefold(), field_id.casefold() + "s"}
    words = re.findall(r"\d+(?:\.\d+)?|[^\W\d_]+", value.casefold())
    return [w for w in words if w not in noise] or words


def value_matches(value: str, gold: GoldAnswer, field_id: str) -> bool:
    found = value_words(value, field_id)
    for accepted in (gold.value, *gold.aliases):
        wanted = value_words(accepted, field_id)
        if found == wanted or (gold.match == "contains" and set(wanted) <= set(found)):
            return True
    return False


def _split(fields: list[dict]) -> tuple[dict[str, dict], list[dict[str, dict]]]:
    """Saved fields -> (paper-level answers, experiment rows in number order)."""
    paper, rows = {}, {}
    for item in fields:
        match = EXPERIMENT_ID.fullmatch(item["field_id"])
        if match:
            rows.setdefault(int(match.group(1)), {})[match.group(2)] = item
        else:
            paper[item["field_id"]] = item
    return paper, [rows[number] for number in sorted(rows)]


def _best_pairs(scores: list[list[int]]) -> list[tuple[int, int]]:
    """Pair predicted rows with gold rows (each used once) for the highest total."""
    if not scores or not scores[0]:
        return []
    width = len(scores[0])
    best: dict[int, tuple[int, tuple]] = {0: (0, ())}  # used gold rows -> (total, pairs)
    for i, line in enumerate(scores):
        step = dict(best)  # row i may also stay unpaired
        for used, (total, pairs) in best.items():
            for j in range(width):
                if line[j] and not used & (1 << j):
                    key, new = used | (1 << j), (total + line[j], (*pairs, (i, j)))
                    if key not in step or new[0] > step[key][0]:
                        step[key] = new
        best = step
    return list(max(best.values(), key=lambda item: item[0])[1])


def _ratio(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


def scores(correct: int, wrong: int, missed: int) -> dict:
    whole = 2 * correct + wrong + missed
    return {
        "correct": correct, "wrong": wrong, "missed": missed,
        "precision": _ratio(correct, correct + wrong),
        "recall": _ratio(correct, correct + missed),
        "f1": round(2 * correct / whole, 3) if whole else None,
    }


def evaluate(extraction: dict, gold: GoldExtraction) -> dict:
    """Compare an extraction (worker result or GET /extractions/{id}) with its key.

    Score what the model saved, before a reviewer corrects it.
    """
    paper, rows = _split(extraction["fields"])
    unknown = ({*paper, *(f for row in rows for f in row)} - gold.field_ids())
    if unknown:
        raise ValueError(f"The answer key says nothing about: {', '.join(sorted(unknown))}")

    per_experiment = {f for row in gold.experiments for f in row}
    count = {f: {"correct": 0, "wrong": 0, "missed": 0, "flagged": 0}
             for f in sorted(gold.field_ids() - set(gold.ignored))}
    wrong, missed = [], []

    def value_of(item):
        return item["value"] if item and item["status"] == "reported" else None

    def is_flagged(item):
        return item is not None and item["status"] == "needs_review"

    def add_wrong(field_id, value, expected):
        count[field_id]["wrong"] += 1
        wrong.append({"field": field_id, "value": value, "expected": expected})

    def add_missed(field_id, expected, flagged):
        count[field_id]["missed"] += 1
        count[field_id]["flagged"] += flagged
        missed.append({"field": field_id, "expected": expected, "flagged": flagged})

    # --- fields with one value for the whole paper, and fields without any value
    for field_id in [*gold.paper_answers, *gold.absent]:
        items = [paper.get(field_id), *(row.get(field_id) for row in rows)]
        values = {tuple(value_words(v, field_id)): v for v in map(value_of, items)
                  if v is not None}  # a repeated value counts once
        answer = gold.paper_answers.get(field_id)
        right = [v for v in values.values() if answer and value_matches(v, answer, field_id)]
        count[field_id]["correct"] += bool(right)
        for value in values.values():
            if value not in right:
                add_wrong(field_id, value, answer.value if answer else None)
        if answer and not right:
            add_missed(field_id, answer.value, any(map(is_flagged, items)))

    # --- experiment rows
    shared = {f: item for f, item in paper.items() if f in per_experiment}
    predicted = [{f: row.get(f) or shared.get(f) for f in per_experiment} for row in rows]
    if not predicted and shared:
        predicted = [{f: shared.get(f) for f in per_experiment}]

    def hits(row, gold_row):
        return sum(value_of(row[f]) is not None and value_matches(value_of(row[f]), answer, f)
                   for f, answer in gold_row.items())

    pairs = dict(_best_pairs([[hits(row, g) for g in gold.experiments] for row in predicted]))
    linked = 0
    for i, row in enumerate(predicted):
        gold_row = gold.experiments[pairs[i]] if i in pairs else {}
        linked += bool(gold_row) and hits(row, gold_row) == len(gold_row)
        for field_id in sorted(per_experiment):
            value, answer = value_of(row[field_id]), gold_row.get(field_id)
            if value is not None and answer and value_matches(value, answer, field_id):
                count[field_id]["correct"] += 1
                continue
            if value is not None:
                add_wrong(field_id, value, answer.value if answer else None)
            if answer:
                add_missed(field_id, answer.value, is_flagged(row[field_id]))
    for j, gold_row in enumerate(gold.experiments):
        if j not in pairs.values():
            for field_id, answer in gold_row.items():
                add_missed(field_id, answer.value, False)

    # --- absent fields: "no value" is the right answer
    absent_right = sum(count[f]["wrong"] == 0 for f in gold.absent)
    return {
        "paper": gold.paper,
        "fields": {f: {**scores(c["correct"], c["wrong"], c["missed"]), "flagged": c["flagged"]}
                   for f, c in count.items()},
        "total": _total(count.values()),
        "experiments": {"expected": len(gold.experiments), "predicted": len(rows),
                        "complete": linked},
        "absent": {"expected": len(gold.absent), "correct": absent_right},
        "wrong_values": wrong,
        "missed_values": missed,
    }


def _total(counts) -> dict:
    counts = list(counts)
    summed = {k: sum(c[k] for c in counts) for k in ("correct", "wrong", "missed", "flagged")}
    return {**scores(summed["correct"], summed["wrong"], summed["missed"]),
            "flagged": summed["flagged"]}


def summarize(reports: list[dict]) -> dict:
    """Totals over several papers; every value weighs the same (micro average)."""
    fields = sorted({f for r in reports for f in r["fields"]})
    return {
        "papers": len(reports),
        "total": _total(r["total"] for r in reports),
        "fields": {f: _total(r["fields"][f] for r in reports if f in r["fields"])
                   for f in fields},
        "experiments": {k: sum(r["experiments"][k] for r in reports)
                        for k in ("expected", "predicted", "complete")},
        "absent": {k: sum(r["absent"][k] for r in reports) for k in ("expected", "correct")},
    }
