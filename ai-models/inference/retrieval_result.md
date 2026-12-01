# Fahemni - BGE + FAISS Retrieval Prototype

## Overview

This document describes the Week 1 semantic retrieval prototype for Fahemni.

The prototype uses `BAAI/bge-small-en-v1.5` to generate dense vector embeddings and FAISS to retrieve relevant research-paper passages.

The purpose is to validate semantic retrieval before integrating it into Fahemni's retrieval-augmented generation (RAG) pipeline.

## Environment and dependencies

- Python: 3.12.13
- Embedding model: `BAAI/bge-small-en-v1.5`
- Sentence Transformers: 6.3.0
- FAISS CPU: 1.16.0
- Operating system: Windows

Install dependencies from the repository root:

```powershell
python -m pip install -r requirements-dev.txt
```

The embedding model is downloaded and cached locally on first use. Model weights must not be committed to Git.

## Retrieval implementation

The prototype is implemented in:

`services/api/app/rag/retrieval_prototype.py`

The retrieval workflow consists of:

1. Loading four synthetic research-paper passages.
2. Generating normalized BGE embeddings.
3. Creating a FAISS `IndexFlatIP` index.
4. Encoding the user's query using the same embedding model.
5. Ranking passages by inner-product similarity.
6. Returning the top-k passages with their paper identifiers, passage identifiers, text, and similarity scores.

Because the embeddings are normalized, inner-product similarity is equivalent to cosine similarity, up to floating-point precision.

## Synthetic dataset

The initial dataset contains four passages from two fictional research papers.

| Paper ID  | Passage ID | Topic                          |
| --------- | ---------- | ------------------------------ |
| paper_001 | p1         | Retrieval-augmented generation |
| paper_001 | p2         | Dense retrieval and embeddings |
| paper_002 | p1         | Convolutional neural networks  |
| paper_002 | p2         | Image classification           |

No private PDFs or research documents are required.

## Running the prototype

From the repository root:

```powershell
python -m services.api.app.rag.retrieval_prototype
```

The demonstration query is:

> How does retrieval help language models answer questions?

## Initial retrieval results

The prototype returned:

| Rank | Paper ID  | Passage ID | Similarity |
| ---- | --------- | ---------- | ---------- |
| 1    | paper_001 | p1         | 0.8447     |
| 2    | paper_001 | p2         | 0.7896     |

Both retrieved passages are relevant to the demonstration query.

These results demonstrate successful retrieval on a small synthetic dataset. They do not establish retrieval accuracy on real research papers.

## Paper filtering

The retriever supports an optional `paper_id` argument.

When provided, results are restricted to passages associated with the requested paper.

The current implementation performs a full-index search before applying the paper filter. This is suitable for the prototype but may be inefficient for larger datasets.

## Automated verification

Run the retrieval unit tests:

```powershell
python -m pytest tests/unit/test_retrieval_prototype.py -v
```

Six tests cover:

- Retrieval of a relevant passage
- Filtering by paper identifier
- Rejection of empty queries
- Rejection of invalid `top_k` values
- Rejection of searches before index creation
- Rejection of empty passage collections

The tests use deterministic mock embeddings and do not require a downloaded BGE model or GPU.

Run both inference and retrieval test suites:

```powershell
python -m pytest tests/unit/test_ollama_benchmark.py tests/unit/test_retrieval_prototype.py -v
```

Expected result: eight passing tests.

Run Ruff:

```powershell
python -m ruff check services/api/app/rag/retrieval_prototype.py tests/unit/test_retrieval_prototype.py
```

Expected result: `All checks passed!`

## Known limitations

- The dataset contains only four synthetic passages.
- The prototype currently supports English-language embeddings.
- Retrieval quality has not been evaluated using a labeled benchmark dataset.
- No PDF parsing or automatic text chunking is implemented.
- The FAISS index is held in memory and is rebuilt each time the script runs.
- Paper filtering is performed after searching the complete index.
- The prototype does not currently support persistent vector storage.
- Similarity scores are not calibrated probabilities.
- Retrieved passages have paper and passage identifiers but no page-number metadata.
- Integration with Qwen-based answer generation has not yet been implemented.

## Next steps

- Define shared retrieval request and response schemas.
- Integrate passage extraction and chunking with the PDF ingestion workstream.
- Evaluate retrieval using labeled queries and relevance judgments.
- Add source metadata required for citations.
- Integrate retrieval results into the Qwen RAG pipeline.
- Track retrieval experiments and metrics using MLflow.
