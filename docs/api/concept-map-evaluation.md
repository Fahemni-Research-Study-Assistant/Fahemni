# Concept-map evaluation: answer keys and scoring

> Scores after the Week 6 fixes: `week6-extraction-concept-fixes.md`. The scores below are
> the earlier baseline.

Week 4, GitHub #18 (owner: Rama), second task: "Map relationship evaluation
fixtures". Week 2 showed by eye that the concept graph had few prerequisite links.
This work makes that **measurable**: hand-labelled answer keys for three sample
papers, and a scorer that compares any generated graph with them. It prepares the
Week 5 precision/recall/F1 evaluation (#23).

| File | Role |
|---|---|
| `services/api/tests/fixtures/concept_eval/*.gold.json` | Answer keys (one per paper) |
| `services/api/tests/fixtures/sample_statistics_paper.pdf`, `sample_biology_paper.pdf` | New sample papers |
| `services/api/tests/fixtures/make_concept_eval_papers.py` | Regenerates the two new PDFs |
| `services/api/app/concepts/evaluation.py` | Answer-key format (`GoldGraph`) and scoring |
| `services/api/scripts/concept_eval.py` | Score a saved graph, or build and score all papers with Qwen |
| `services/api/tests/test_concept_evaluation.py` | Tests for the answer keys and the scorer |

## The papers

All three are original short texts written for Fahemni, free of copyright, in
three subjects. Each one states its prerequisites in plain words, so every link
in the answer key can be backed by a quote.

| Paper | Subject | Required concepts | Required links | Acceptable links |
|---|---|---|---|---|
| `sample_concept_paper.pdf` (from Week 2) | Machine learning | 10 (+4 optional) | 6 | 10 |
| `sample_statistics_paper.pdf` | Statistics | 8 (+3 optional) | 9 | 8 |
| `sample_biology_paper.pdf` | Molecular biology | 11 (+3 optional) | 10 | 13 |
| **Total** | | **29** | **25** | **31** |

## Answer-key format

```json
{
  "schema_version": "1.0",
  "paper": "sample_statistics_paper.pdf",
  "title": "...", "labelled_by": "Rama", "labelled_on": "2026-12-16",
  "concepts": [
    {"id": "standard-deviation", "label": "standard deviation",
     "aliases": ["standard deviations", "sd"], "required": true,
     "page": 2, "evidence": "The standard deviation is the square root of the variance"}
  ],
  "links": [
    {"prerequisite": "variance", "dependent": "standard-deviation",
     "why": "The standard deviation is the square root of the variance.",
     "evidence": "The standard deviation is the square root of the variance"}
  ],
  "acceptable_links": [
    {"prerequisite": "mean", "dependent": "z-score", "why": "A z-score is measured from the mean."}
  ]
}
```

- **Required concepts** must be in a good map. **Optional** concepts (`"required": false`)
  are correct extras, so finding them is never counted as a mistake.
- **Aliases** are other names for the same idea, used to match the model's labels.
  Matching ignores case, hyphens and punctuation.
- **Required links** are prerequisites the paper clearly states. Each has a reason
  and a quote.
- **Acceptable links** are defensible alternatives that a teacher would not mark
  wrong. Some ambiguous pairs are acceptable in both directions, for example
  learning rate ↔ gradient descent.

The format is checked when it is loaded: unique IDs, no name shared by two
concepts, links between known concepts, no self-links or repeats, evidence on every
required link, and no cycle in the required links. A test checks that every
quote really is in the PDF, on the stated page for concepts.

## Scoring

| Predicted link | Counted as |
|---|---|
| A required link | **correct** |
| An acceptable link, or implied by required links (A → B → C makes A → C acceptable) | **acceptable** |
| The opposite direction of a correct or acceptable link | **reversed** |
| Anything else | **wrong** |
| One end not matched to the answer key | **unscorable** (listed, and counted in overall precision) |

- **Concept precision** = matched concepts (required or optional) / predicted concepts.
- **Concept recall** = required concepts found / required concepts.
- **Link precision** = (correct + acceptable) / links between two matched concepts.
- **Overall link precision** = (correct + acceptable) / all different predicted links. Links
  to unknown concepts count as not right, so they cannot make the result look better than
  it is. It is the stricter number: a link to a sensible concept that is missing from the
  key also counts against it. Report it together with link precision.
- **Link recall** = correct / required links.
- **Reachable link recall** only counts required links whose two concepts were both
  found. Low recall with high reachable recall means the model is missing *concepts*;
  low reachable recall means it is missing *links*.
- **Order violations**: required links whose dependent comes before its prerequisite
  in the predicted learning order.
- Totals over several papers are micro-averaged (counts are summed first).

## Run it

From `services/api`:

```powershell
# score a saved graph, no model needed
python -m scripts.concept_eval score tests/fixtures/concept_eval/sample_concept_paper.gold.json graph.json
# build graphs for all three papers with local Qwen, then score them
python -m scripts.concept_eval run --out report.json --save-graphs graphs
python -m scripts.concept_eval run --model qwen2.5:7b
# tests (no model, no database)
python -m pytest tests/test_concept_evaluation.py -v
```

## Baseline

One live run, 16 December 2026: `qwen2.5:3b` through Ollama 0.40.22, prompt
`concepts-v3`, temperature 0, `num_ctx` 16384, on the same laptop as Week 2.

| Paper | Time | Concept P | Concept R | Link P | Overall link P | Link R | Reachable link R |
|---|---|---|---|---|---|---|---|
| Machine learning | 13.5 s | 1.00 | 0.50 (5/10) | 0.50 | 0.50 (1/2) | 0.17 (1/6) | 0.50 |
| Statistics | 16.2 s | 0.86 | 0.75 (6/8) | 1.00 | 0.80 (4/5) | 0.00 (0/9) | 0.00 |
| Biology | 21.3 s | 1.00 | 0.55 (6/11) | 0.75 | 0.75 (3/4) | 0.20 (2/10) | 0.67 |
| **Total (micro)** | | **0.94** | **0.59** | **0.80** | **0.73** (8/11) | **0.12** | |

Concept F1 0.72, link F1 0.21 (also 0.21 with overall precision), no order violations.
Overall link precision was added on 25 December 2026 from a repeated run that gave the
same scores. The one unscorable link was mean → sample mean.

What it shows:
- **Concepts are precise but incomplete.** Almost everything Qwen names is right,
  but about 4 in 10 required concepts are missing. Many are the paper's central
  ideas, for example gradient descent, codon and variance.
- **Links are the weak point.** Qwen finds 3 of 25 required links. Its links are
  usually defensible (precision 0.80, overall 0.73), but they are mostly "hub" links from one concept,
  such as five links all starting from *mean* in statistics. Some of those count as
  acceptable only because they skip a step (mean → standard deviation, skipping
  variance).
- **Missing links are not only missing concepts.** In statistics, 6 required links
  had both concepts found and none was predicted (reachable recall 0.00).
- The recorded Week 2 run scores the same as this one on the machine-learning paper
  (concepts 0.60 recall, links 1/6). It is kept as a test
  (`test_week2_recorded_graph_baseline`).

Next steps this supports: compare `qwen2.5:7b`, change the prompt to ask for links
between consecutive steps, and repeat runs to measure variation (Week 5, #23).

## Known limitations

- **Small and simple.** Three short papers written for the test, labelled by one
  person. Real papers are longer and less explicit, and a second labeller would
  make the keys more reliable. This is a fixture set, not the final evaluation
  (Week 5, #23).
- **Name matching only.** A concept the model names differently from every alias
  counts as unmatched, even if the idea is right. Extend the aliases when that
  happens.
- **Meaning is not checked.** The scorer checks which concepts and links exist,
  not whether the explanations are correct.
- **One run per paper.** Qwen at temperature 0 is close to repeatable, but
  numbers can move slightly between runs and Ollama versions.
