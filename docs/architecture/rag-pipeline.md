# Fahemni RAG Architecture

## Overview

The retrieval-augmented generation (RAG) subsystem provides
research-paper-grounded study assistance through FastAPI.

Supported features:

- Cited question answering.
- Full-paper summarization.
- Section-level summarization.
- Jargon explanation.
- Paper-grounded and general background explanation.

## Architecture

```mermaid
flowchart TD
    A[Uploaded PDF] --> B[PDF extraction]
    B --> C[Stored paper passages]
    C --> D[Section-aware passage preparation]
    D --> E[BGE embeddings]
    E --> F[FAISS index]
    F --> G[Relevant evidence retrieval]
    D --> H[Section-aware summary batching]
    G --> I[Grounded prompt construction]
    H --> I
    I --> J[Ollama Qwen 2.5 3B]
    J --> K[Response validation]
    K --> L[Canonical citation resolution]
    L --> M[FastAPI response]
```

## Retrieval Configuration

| Parameter | Value |
|---|---|
| Embedding model | BAAI/bge-small-en-v1.5 |
| Vector index | FAISS IndexFlatIP |
| Embedding normalization | Enabled |
| Default top-k | 3 |
| Chunk size | 1000 characters |
| Chunk overlap | 150 characters |
| Context budget | 6000 characters |

Retrieval is restricted to the requested paper.
Passage metadata preserves page numbers, section titles,
source identifiers and character offsets.

## Generation

Question answering uses the V3 grounded prompt.
The model is instructed to answer using supplied evidence
and abstain when evidence is insufficient.

Study features use structured claim generation where applicable.
Short source identifiers are resolved to canonical citations
by application code.

## Reliability

Structured study generation includes:

- Schema validation.
- Allowed-source validation.
- Bounded corrective retries.
- Summary passage coverage validation.
- Duplicate claim reduction.
- Labelled extractive recovery.
- Canonical citation validation.

Extractive recovery uses original paper evidence rather than
inventing unsupported generated claims.

Background responses distinguish paper evidence from general
educational knowledge. General background is not attributed
to the research paper.

Model service unavailability remains an explicit API error.

## API Endpoints

All endpoints use POST requests.

| Endpoint | Purpose |
|---|---|
| /papers/{paper_id}/ask | Cited question answering |
| /papers/{paper_id}/summary | Full-paper summary |
| /papers/{paper_id}/section-summary | Section summary |
| /papers/{paper_id}/jargon/explain | Jargon explanation |
| /papers/{paper_id}/background | Background explanation |

## Source Modules

| Module | Responsibility |
|---|---|
| passage_preparation.py | Section-aware chunk preparation |
| retrieval_prototype.py | Embedding and FAISS retrieval |
| rag_schemas.py | RAG schemas and grounded prompts |
| generation.py | Ollama generation adapters |
| citation_validator.py | Citation integrity validation |
| study_features.py | Study feature generation and recovery |
| pipeline.py | RAG orchestration |
| api_schemas.py | Public API contracts |
| routers/rag.py | FastAPI endpoint integration |

The RAG modules are located under services/api/app/rag.
The API router is located under services/api/app/routers.

## Known Limitations

- Citation validation does not establish semantic entailment.
- Answerable questions can occasionally produce false abstention.
- Extractive background evidence can end mid-sentence.
- Full summaries combine section-aware batches.
- Context budgeting uses character counts rather than exact token counts.
- Section detection depends on recognizable document headings.
- Retrieval indexes are rebuilt for request-local pipelines.
- Selection-aware frontend integration requires further verification.
- Evaluation currently uses small synthetic datasets.

Broader retrieval and generation evaluation is planned for
later project milestones.
