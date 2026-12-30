# Filling the comparison table with small questions (`extraction-v7`)

Owner: Rama. Code: `services/api/app/extraction/cells.py`. It replaces the single large question of
`builder.py` in the worker. The storage format, the jobs and the endpoints did not change
(`batch-extraction.md`), and there is no new package or migration.

## Why

With the first method most cells of papers from other subjects needed a review: the model had to
answer all fields at once and copy its quotes exactly, and a correct value next to the wrong quote
was withheld.

## How one paper is read

| Step | What happens |
|---|---|
| 1. Number the sentences | The model answers "sentence 12", so a quote is always the paper's own text. The list of references is left out |
| 2. Sort the columns | Once per table: name, number or text, and whether a paper can have several (one per result). "The main ..." and "the most important ..." mean one answer |
| 3. Read the results | Only if a name **and** its number are asked, for example model and accuracy. One question for all rows, so a number stays with its model |
| 4. Clean the rows | Results of cited papers go out; one system on one dataset keeps its final number, not a training value or one class |
| 5. Ask the other fields | One question each. A long paper is searched by meaning and by words together (hybrid retrieval) |
| 6. Check in code | A number must be in the sentence exactly (`0.8872` and `88.72%` are the same); a text may be reworded |
| 7. Check by the model | "What does the column ask for, what does the cell give, do they match?" |
| 8. Search again | An empty or refused cell gets one more search, in other parts of the paper |

No rule depends on the subject of a paper or on the name of a field.

## What a cell can say

| Status | On the page | Meaning |
|---|---|---|
| `reported` | the value | The checks passed; the sentence is the evidence |
| `not_reported` | Not found in the paper | The reason says if the whole paper was read or searched twice |
| `needs_review` | Needs review | Doubtful. The button under it shows the possible answer, and "Review / edit" fills it in |

## Settings

`EXTRACTION_MODEL` (default: `CHAT_MODEL`, else `qwen3.5:4b`), with the context of the chat
(`CHAT_NUM_CTX`), so that Ollama does not load the model twice. Without that model, `OLLAMA_MODEL`
answers; this combination was not measured.

The first method stays in `builder.py` for the scripts of the Week 6 and Week 7 evaluations. Their
published results describe that method.

## Results

Measured on 30 December 2026 with `qwen3.5:4b` on an RTX A2000 (4 GB).

| Papers | First method | This method |
|---|---|---|
| 5 real AI papers of Week 7, F1 | 0.690 | 1.000 |
| 5 real AI papers, wrong values / cells to review | 4 / 22 of 49 | 0 / 0 of 35 |
| 8 invented papers of Week 7, F1 | 0.800 | 1.000 |
| 4 papers of other subjects, general fields: cells to review | 28 of 35 | 3 of 20 |

**These papers are not unseen any more.** Mistakes on them were used to improve the method, so the
scores show that the known mistakes are gone, not how good it is on a new paper. The last row has no
answer key: it counts reviews, not correct answers.

Three papers that were not used before (a physics experiment, a 29-page review, a software paper)
with five other fields: 15 of 19 cells had a value, 2 were not found and 2 needed a review. Two values were
weak, both for "the most important measured value". The physics paper then led to one more rule: a
column that asks for "the most important" or "the main" thing gives one answer. A fair measurement
needs new papers with keys that a person has checked.

Time: about 20 to 60 seconds for a short paper and 1 to 2 minutes for a long one, or for one with a
large results table. A laptop that gets hot is slower.


## Known limits

- **Not perfect.** The second check is done by the same small model. A wrong answer can still pass, so
  look at the evidence before you use a value.
- **Tables are plain text.** Rows and columns are lost when the PDF is read; a complex table can be
  misread or missed.
- **Pictures, charts and scanned pages** are not read.
- **At most 10 results** of one paper become rows; a warning says so.
- **Short texts keep the paper's words** and can be general when the paper is.
