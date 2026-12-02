# Fahemni - RAG Prompt and Response Schemas

## Overview

This document describes the Week 1 data contracts for Fahemni's retrieval-augmented generation (RAG) pipeline.

The schemas are implemented using Pydantic and define how student questions, retrieved passages, generated answers, and citations are represented and validated.

Implementation file: `services/api/app/rag/rag_schemas.py`

## Components

### RAGRequest

Represents a student's question about a research paper.

Fields:

- `paper_id`: Non-empty research-paper identifier
- `question`: Non-empty student question
- `top_k`: Number of passages requested, default 3, allowed range 1–20

Leading and trailing whitespace is removed from the paper identifier and question. Unknown fields are rejected.

### RetrievedPassage

Represents a passage returned by the semantic retrieval component.

Fields:

- `paper_id`: Source paper identifier
- `passage_id`: Source passage identifier
- `text`: Retrieved passage content
- `score`: Similarity score between -1.0 and 1.0

### Citation

Represents a reference to a supporting passage.

Fields:

- `paper_id`: Source paper identifier
- `passage_id`: Source passage identifier
- `page_number`: Optional positive page number

### RAGResponse

Represents the structured answer returned by the RAG pipeline.

Fields:

- `paper_id`: Research-paper identifier
- `question`: Original student question
- `answer`: Generated answer
- `citations`: List of supporting citation objects
- `model_name`: Language model identifier

The response supports JSON serialization and validation.

## Grounded prompt construction

The `build_grounded_prompt()` function accepts a question and a list of retrieved passages.

It constructs a prompt that:

1. Identifies Fahemni as a research-paper learning assistant.
2. Instructs the model to use only the supplied passages.
3. Prohibits invented facts and references.
4. Requests an insufficient-evidence response when the context does not support an answer.
5. Specifies citation identifiers in the format `[paper_id:passage_id]`.

These instructions encourage source-grounded generation but do not guarantee factual correctness or citation accuracy.

## Example request

```json
{
  "paper_id": "paper_001",
  "question": "What is retrieval-augmented generation?",
  "top_k": 3
}
```

## Example response

The following illustrates the expected response structure; it is not an actual Qwen-generated answer.

```json
{
  "paper_id": "paper_001",
  "question": "What is retrieval-augmented generation?",
  "answer": "Retrieval-augmented generation combines information retrieval with language model generation.",
  "citations": [
    {
      "paper_id": "paper_001",
      "passage_id": "p1",
      "page_number": null
    }
  ],
  "model_name": "qwen2.5:3b"
}
```

## Automated verification

Run the schema tests from the repository root:

```powershell
python -m pytest tests/unit/test_rag_schemas.py -v
```

Expected result: 12 passing tests.

Run Ruff:

```powershell
python -m ruff check services/api/app/rag/rag_schemas.py tests/unit/test_rag_schemas.py
```

Expected result: `All checks passed!`

## Known limitations

- The schemas are not yet integrated with the FastAPI backend.
- Prompt construction does not execute Qwen inference.
- Citation identifiers are not automatically checked against retrieved passages.
- Citation support for individual answer claims is not verified.
- Page numbers depend on metadata supplied by the PDF ingestion component.
- Prompt instructions alone cannot prevent hallucinations or prompt injection.
- Cross-field consistency between request, retrieved passages, and response is not enforced.
- Token-budget management and prompt truncation are not implemented.

## Next steps

- Integrate the schemas with the retrieval and inference components.
- Add citation validation against retrieved evidence.
- Coordinate API contracts with the backend workstream.
- Track inference and retrieval experiments using MLflow.
