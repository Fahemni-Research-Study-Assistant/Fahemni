# Jargon

`POST /papers/{paper_id}/jargon/generate` explains difficult terms of a stored paper and saves them. The Jargon card of the workspace uses it.

| Request | Result |
|---|---|
| `{}` | The model chooses up to eight important terms of the paper that are not saved yet, and explains them (about a minute) |
| `{"term": "energy score"}` | Explains one typed or selected term of at most eight words; a saved term is returned without asking the model |

The response is a list of saved entries, in the format of `GET /papers/{paper_id}/jargon` (see `study-records.md`). Entries are removed with `DELETE /papers/{paper_id}/jargon/{jargon_id}`.

- The model gets the title, selected sentences, the abbreviations with the full names the paper gives them, and the phrases the paper repeats. A chosen term that is not in the paper is dropped.
- Each term is explained from up to five sentences of the paper that name it. A sentence with a number that is not in them is left out.
- `explanation_origin` is `paper` when at least half of the words of the explanation are in those sentences, else `additional_background`. This compares words; it does not prove that an explanation is right, so the card links each term to its page and sentence.

It uses the model of the chat (`CHAT_MODEL`, see `paper-chat.md`). The older `POST /papers/{paper_id}/jargon/explain` (see `rag.md`) is unchanged and not used by the card: in live tests on 30 December 2026 it invented a full name for "GRPO" and took more than 45 seconds for "energy score".

Errors: 404 unknown paper, 422 not a short term, 502 no usable explanation, 503 database or Ollama unavailable. Nothing is saved after an error.
