# Paper chat

`POST /papers/{paper_id}/chat` answers questions about one stored paper. The workspace chat uses it whenever a paper is open.

Request: `{"question": "Summarize the paper", "history": [{"question": "...", "answer": "..."}]}`. `history` is optional: up to four earlier turns, oldest first, so that "make it shorter" works.

Response: `{"answered": true, "answer": "...", "sources": [{"page_number": 1, "quote": "..."}]}`.

| Question | What the model may use |
|---|---|
| Summary, main findings, "what is it about?" | The abstract, the conclusion and sentences from the rest |
| Summary of a section ("section 2.1", "the methods") | Only that section |
| Limitations | Sentences that admit a limit ("cannot", "limited to", "future work") |
| Authors, title | The text before the abstract |
| "Explain figure 2" | Its caption and the sentences that mention it |
| Anything else | The sentences that match the question best, then the abstract and conclusion |

The sentences are given without numbers: with numbered ones the small model often answered "1" or "see sentence 5".

Sentences whose words or numbers are not in the paper are removed. This does not prove that every paraphrase is right, so the reader sees the pages and quotations. When the paper does not contain the answer, `answered` is false and `sources` holds the closest sentences, if any. For a concept ("What is a Bayesian network?") the workspace then asks `/study/ask` and labels the answer as general knowledge.

Errors: 404 unknown paper, 422 invalid question, 502 unusable model reply, 503 database or Ollama unavailable. `CHAT_NUM_CTX` (default 4096) keeps the model on a small GPU, and every reply has a length limit.
