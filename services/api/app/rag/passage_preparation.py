"""Prepare section-aware retrieval passages from stored papers."""

from app.rag.retrieval_prototype import Passage
from app.services.section_anchor import find_sections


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
    current_section = None

    for source in paper["passages"]:
        text = source["text"]

        if not text.strip():
            continue

        base_offset = source.get("start_offset") or 0

        if source.get("section_title"):
            current_section = source["section_title"]

        sections = find_sections(text)
        boundaries = []
        region_start = 0

        for section in sections:
            position = section["start_offset"]

            if position > region_start:
                boundaries.append(
                    (region_start, position, current_section)
                )

            current_section = section["title"]
            region_start = position

        if region_start < len(text):
            boundaries.append(
                (region_start, len(text), current_section)
            )

        chunk_number = 1

        for region_start, region_end, section_title in boundaries:
            start = region_start

            while start < region_end:
                end = min(start + chunk_size, region_end)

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
                            section_title=section_title,
                            start_offset=base_offset + start + leading,
                            end_offset=base_offset + end - trailing,
                        )
                    )

                    chunk_number += 1

                if end == region_end:
                    break

                start = end - overlap

    if not prepared:
        raise ValueError("Paper contains no searchable text.")

    return prepared