
"""Prepare retrieval passages from Fahemni's stored paper contract."""

from app.rag.retrieval_prototype import Passage


def prepare_passages(
    paper: dict,
    chunk_size: int = 1000,
    overlap: int = 150,
) -> list[Passage]:
    """Split stored passages while preserving source metadata."""

    if chunk_size < 1:
        raise ValueError("Chunk size must be positive.")

    if not 0 <= overlap < chunk_size:
        raise ValueError("Overlap must be smaller than chunk size.")

    paper_id = paper["paper_id"]
    prepared = []

    for source in paper["passages"]:
        text = source["text"]

        if not text.strip():
            continue

        base_offset = source.get("start_offset") or 0
        start = 0
        chunk_number = 1

        while start < len(text):
            end = min(start + chunk_size, len(text))
            raw_chunk = text[start:end]
            chunk = raw_chunk.strip()

            if chunk:
                leading = len(raw_chunk) - len(raw_chunk.lstrip())
                trailing = len(raw_chunk) - len(raw_chunk.rstrip())

                prepared.append(
                    Passage(
                        paper_id=paper_id,
                        passage_id=(
                            f"{source['passage_id']}-c{chunk_number}"
                        ),
                        text=chunk,
                        page_number=source["page_number"],
                        source_id=source["source_id"],
                        section_title=source.get("section_title"),
                        start_offset=base_offset + start + leading,
                        end_offset=base_offset + end - trailing,
                    )
                )

            if end == len(text):
                break

            start = end - overlap
            chunk_number += 1

    if not prepared:
        raise ValueError("Paper contains no searchable text.")

    return prepared
