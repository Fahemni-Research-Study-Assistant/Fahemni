"""Rules of the acceptance check, scripts/acceptance_check.py: what passes and what fails (#28)."""

# Lowest accepted scores, a little below the ones measured in Week 6
# (docs/api/week6-extraction-concept-fixes.md). They catch a change that makes the results
# worse; they do not say that the results are good enough for every paper.
LIMITS = {
    ("extraction", "dev"): {"precision": 0.95, "recall": 0.85, "f1": 0.90},
    ("extraction", "check"): {"precision": 0.95, "recall": 0.80, "f1": 0.85},
    ("concept", "dev"): {"concept_f1": 0.75, "link_overall_precision": 0.55,
                         "link_overall_f1": 0.48},
    ("concept", "check"): {"concept_f1": 0.90, "link_overall_precision": 0.85,
                           "link_overall_f1": 0.80},
}


def result(name: str, problems: list[str], detail: str) -> dict:
    return {"check": name, "passed": not problems, "detail": "; ".join(problems) or detail}


def judge_scores(name: str, scores: dict, limits: dict) -> dict:
    low = [f"{key} {scores[key]} is below {limit}" for key, limit in limits.items()
           if scores[key] is None or scores[key] < limit]
    return result(name, low, ", ".join(f"{key} {scores[key]}" for key in limits))


def judge_batch(batch: dict) -> dict:
    problems = [*batch["problems"], *batch["unexpected_failures"].values()]
    if batch["finished"] != batch["papers"] - 1 or batch["failed"] != 1:
        problems.append(f"{batch['finished']} finished and {batch['failed']} failed")
    if batch["recovery"] != "automatic" or not batch["interrupted_papers"]:
        problems.append("no paper was interrupted, so recovery was not tested")
    if not batch["values"] or batch["values"]["f1"] != 1.0:
        problems.append("a saved value is wrong or missing")
    return result("Batch continues by itself after all workers are killed", problems,
                  f"{batch['finished']} papers finished, {batch['interrupted_papers']} "
                  "interrupted, nobody pressed run")


def judge_quotes(records: list[dict], pages: dict[str, dict[int, str]]) -> dict:
    """Every reported value must have a quote that is really on the page it names."""
    problems, count = [], 0
    for record in records:
        for field in record["fields"]:
            if field["status"] != "reported":
                continue
            count += 1
            quotes = field["evidence"]
            if not quotes:
                problems.append(f"{field['field_id']} has no quote")
            for item in quotes:
                text = pages[record["paper_id"]].get(item["page"], "")
                if " ".join(item["quote"].split()) not in " ".join(text.split()):
                    problems.append(f"{field['field_id']}: the quote is not on page {item['page']}")
    if not count:
        problems.append("no value was reported")
    return result("Every saved value has a quote from its paper", problems,
                  f"{count} values checked")
