
"""BGE + FAISS semantic retrieval prototype for Fahemni."""

from contextlib import nullcontext
from dataclasses import dataclass

import faiss
import numpy as np
from sentence_transformers import SentenceTransformer

MODEL_NAME = "BAAI/bge-small-en-v1.5"


@dataclass(frozen=True)
class Passage:
    paper_id: str
    passage_id: str
    text: str
    page_number: int | None = None
    source_id: str | None = None
    section_title: str | None = None
    start_offset: int | None = None
    end_offset: int | None = None


SAMPLE_PASSAGES = [
    Passage(
        paper_id="paper_001",
        passage_id="p1",
        text=(
            "Retrieval-augmented generation combines information "
            "retrieval with language model generation to produce "
            "answers grounded in relevant documents."
        ),
    ),
    Passage(
        paper_id="paper_001",
        passage_id="p2",
        text=(
            "Dense retrieval uses neural embedding models to "
            "represent passages and queries as numerical vectors."
        ),
    ),
    Passage(
        paper_id="paper_002",
        passage_id="p1",
        text=(
            "Convolutional neural networks extract visual features "
            "from images using learned convolutional filters."
        ),
    ),
    Passage(
        paper_id="paper_002",
        passage_id="p2",
        text=(
            "Image classification systems assign category labels "
            "to images based on their visual content."
        ),
    ),
]


class SemanticRetriever:
    """Index passages and retrieve semantically similar text."""

    def __init__(self, model_name: str = MODEL_NAME, *, model=None, encode_lock=None):
        self.model = model if model is not None else SentenceTransformer(model_name)
        self._encode_lock = encode_lock
        self.passages: list[Passage] = []
        self.index = None

    def _encode(self, *args, **kwargs):
        with self._encode_lock if self._encode_lock is not None else nullcontext():
            return self.model.encode(*args, **kwargs)

    def build_index(self, passages: list[Passage]) -> None:
        if not passages:
            raise ValueError("Cannot build an index with no passages.")

        embeddings = self._encode(
            [passage.text for passage in passages],
            normalize_embeddings=True,
            convert_to_numpy=True,
        )

        vectors = np.asarray(embeddings, dtype=np.float32)
        self.index = faiss.IndexFlatIP(vectors.shape[1])
        self.index.add(vectors)
        self.passages = list(passages)

    def search(
        self,
        query: str,
        top_k: int = 3,
        paper_id: str | None = None,
    ) -> list[dict]:
        if self.index is None:
            raise RuntimeError("Build the index before searching.")
        if not query.strip():
            raise ValueError("Query cannot be empty.")
        if top_k < 1:
            raise ValueError("top_k must be at least 1.")

        query_embedding = self._encode(
            [query],
            normalize_embeddings=True,
            convert_to_numpy=True,
        )
        query_vector = np.asarray(query_embedding, dtype=np.float32)

        # Search all passages, then apply the optional paper filter.
        scores, indices = self.index.search(query_vector, len(self.passages))

        results = []
        for score, index in zip(scores[0], indices[0]):
            passage = self.passages[int(index)]

            if paper_id is not None and passage.paper_id != paper_id:
                continue

            results.append(
                {
                    "paper_id": passage.paper_id,
                    "passage_id": passage.passage_id,
                    "text": passage.text,
                    "score": float(score),
                    "page_number": passage.page_number,
                    "source_id": passage.source_id,
                    "section_title": passage.section_title,
                    "start_offset": passage.start_offset,
                    "end_offset": passage.end_offset,
                }
            )

            if len(results) >= top_k:
                break

        return results


def main() -> None:
    retriever = SemanticRetriever()
    retriever.build_index(SAMPLE_PASSAGES)

    query = "How does retrieval help language models answer questions?"

    print(f"Embedding model: {MODEL_NAME}")
    print(f"Indexed passages: {len(SAMPLE_PASSAGES)}")
    print(f"Query: {query}\n")

    results = retriever.search(query, top_k=2)

    for rank, result in enumerate(results, start=1):
        print(f"Rank {rank}:")
        print(f"  Paper: {result['paper_id']}")
        print(f"  Passage: {result['passage_id']}")
        print(f"  Similarity: {result['score']:.4f}")
        print(f"  Text: {result['text']}\n")


if __name__ == "__main__":
    main()
