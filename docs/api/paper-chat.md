# Paper chat

`POST /papers/{paper_id}/chat` answers questions about one stored paper. The workspace chat uses it whenever a paper is open.

Request: `{"question": "Summarize the paper", "history": [{"question": "...", "answer": "..."}]}`. `history` is optional: up to four earlier turns, oldest first, so that "make it shorter" works.

Response: `{"answered": true, "answer": "...", "sources": [{"page_number": 1, "quote": "..."}], "general": false, "equations": []}`. `general` is true for answers from general knowledge, which have no sources.

| Question | What the model may use |
|---|---|
| Summary, main findings, "what is it about?" | The abstract, the conclusion and sentences from the rest |
| Summary of a section ("section 2.1", "the methods") | Only that section |
| Limitations | Sentences that admit a limit ("cannot", "limited to", "future work") |
| Authors, title | The text before the abstract |
| "Explain figure 2" | Its caption and the sentences that mention it |
| Anything else | The sentences that match the question best, then the abstract and conclusion |

The sentences are given without numbers: with numbered ones the small model often answered "1" or "see sentence 5".

Sentences whose words or numbers are not in the paper are removed. This does not prove that every paraphrase is right, so the reader sees the pages and quotations. When the paper does not contain the answer, `answered` is false and `sources` holds the closest sentences, if any. If the question was not about the paper at all, the model answers from general knowledge and the workspace labels it.

## Understanding the question

Clear requests, such as "Summarize the paper", are answered at once. For everything else the model first says what the student means: the language, one complete English question, whether it is about the paper, general knowledge or the assistant, and whether it wants an overview, an explanation or a fact. So "whats this about" gets a summary although it matches no fixed phrase. This takes about three seconds more.

## Answering from whole pages

For a question, an explanation or an opinion the model reads about six whole pages: the first page and the pages that fit the question best. It answers in its own words and may judge and compare. Two checks remain: a sentence with a number that is not on those pages is left out, and an answer made mostly of words the paper does not use is not shown as an answer from the paper. Summaries still use selected sentences of the whole paper.

## Languages

Questions may be English, Arabic or Franco (Egyptian Arabic in Latin letters). The model first turns an Arabic or Franco message into an English question, the answer is checked against the paper in English, and only then translated into simple Arabic.

## Equations

The text of a PDF loses the layout of an equation, and a model fills the gaps with guesses. So the workspace cuts a numbered equation out of the open PDF and sends it as `equation` (its number, such as `"6c"`) and `picture` (a PNG in base64). The model reads the picture and explains the symbols from the text around it, in English first and then translated for an Arabic or Franco question. The reader can open the same picture below the answer. The explanation is not checked and may contain mistakes.

A question about an equation without its number returns `answered: false` with `equations`, the numbers that fit best, which the workspace offers as buttons. Formulas in answers are LaTeX between dollar signs and are drawn with KaTeX.

## Model

The chat uses `CHAT_MODEL` (default `qwen3.5:4b`). Download it once with `ollama pull qwen3.5:4b` (3.3 GB); until then the chat uses `OLLAMA_MODEL`, which does not understand Franco. Every other feature and the Week 6 evaluation keep `OLLAMA_MODEL`.

Errors: 404 unknown paper, 422 invalid question, 502 unusable model reply, 503 database or Ollama unavailable. `CHAT_NUM_CTX` (default 8192, about six pages of a paper) keeps the model on a small GPU, and every reply has a length limit.
