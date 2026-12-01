
import re
import xml.etree.ElementTree as ET

import httpx
from app.services.duplicates import normalize_arxiv_id


ARXIV_API = "https://export.arxiv.org/api/query"

ATOM = "{http://www.w3.org/2005/Atom}"
ARXIV = "{http://arxiv.org/schemas/atom}"


class ArxivError(Exception):
    pass


async def lookup_arxiv(arxiv_id: str) -> dict:
    """Retrieve paper metadata from arXiv using its ID."""

    arxiv_id = arxiv_id.strip()

    pattern = r"(?:\d{4}\.\d{4,5}|[a-zA-Z-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?"

    if not re.fullmatch(pattern, arxiv_id):
        raise ValueError("Invalid arXiv ID")

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                ARXIV_API,
                params={"id_list": arxiv_id},
                headers={"User-Agent": "Fahemni/0.1"},
            )
            response.raise_for_status()

    except httpx.HTTPStatusError as exc:
        raise ArxivError("arXiv request failed") from exc

    except httpx.RequestError as exc:
        raise ArxivError("Could not connect to arXiv") from exc

    try:
        root = ET.fromstring(response.content)
        entry = root.find(f"{ATOM}entry")

        if entry is None:
            raise ArxivError("Paper not found")


        returned_url = entry.findtext(f"{ATOM}id", default="")
        returned_id = re.sub(r"^https?://arxiv.org/abs/", "", returned_url)

        if normalize_arxiv_id(returned_id) != normalize_arxiv_id(arxiv_id):
            raise ArxivError("Returned paper ID does not match requested ID")

        title = entry.findtext(f"{ATOM}title", default="")
        published = entry.findtext(f"{ATOM}published", default="")
        abstract = entry.findtext(f"{ATOM}summary", default="")

        authors = [
            author.findtext(f"{ATOM}name", default="")
            for author in entry.findall(f"{ATOM}author")
        ]

        pdf_url = None

        for link in entry.findall(f"{ATOM}link"):
            if link.get("title") == "pdf":
                pdf_url = link.get("href")
                break

        return {
            "arxiv_id": arxiv_id,
            "title": " ".join(title.split()),
            "authors": authors,
            "publication_date": published,
            "abstract": " ".join(abstract.split()),
            "pdf_url": pdf_url.replace("http://arxiv.org/", "https://arxiv.org/") if pdf_url else None,
        }

    except ET.ParseError as exc:
        raise ArxivError("Invalid arXiv response") from exc
