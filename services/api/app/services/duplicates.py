
import hashlib
import re
from urllib.parse import unquote


def normalize_doi(doi: str) -> str:
    """Normalize a DOI for duplicate comparison."""
    doi = unquote(doi.strip()).lower()

    doi = re.sub(
        r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)",
        "",
        doi,
    )

    if not re.fullmatch(r"10\.\d{4,9}/\S+", doi):
        raise ValueError("Invalid DOI")

    return doi


def normalize_arxiv_id(arxiv_id: str) -> str:
    """Normalize an arXiv ID, ignoring version differences."""
    arxiv_id = arxiv_id.strip()

    arxiv_id = re.sub(
        r"^https?://arxiv\.org/(?:abs|pdf)/",
        "",
        arxiv_id,
        flags=re.IGNORECASE,
    )

    arxiv_id = re.sub(r"\.pdf$", "", arxiv_id, flags=re.IGNORECASE)
    arxiv_id = re.sub(r"v\d+$", "", arxiv_id)

    pattern = r"(?:\d{4}\.\d{4,5}|[a-zA-Z-]+(?:\.[A-Z]{2})?/\d{7})"

    if not re.fullmatch(pattern, arxiv_id):
        raise ValueError("Invalid arXiv ID")

    return arxiv_id


def pdf_sha256(data: bytes) -> str:
    """Generate a content hash for a PDF."""
    if not isinstance(data, bytes):
        raise TypeError("PDF content must be bytes")

    return hashlib.sha256(data).hexdigest()


def is_duplicate(
    candidate: dict,
    existing: list[dict],
) -> bool:
    """Check whether a paper matches an existing record."""

    for paper in existing:
        if candidate.get("doi") and paper.get("doi"):
            if normalize_doi(candidate["doi"]) == normalize_doi(paper["doi"]):
                return True

        if candidate.get("arxiv_id") and paper.get("arxiv_id"):
            if normalize_arxiv_id(
                candidate["arxiv_id"]
            ) == normalize_arxiv_id(paper["arxiv_id"]):
                return True

        if candidate.get("sha256") and paper.get("sha256"):
            if candidate["sha256"] == paper["sha256"]:
                return True

    return False

