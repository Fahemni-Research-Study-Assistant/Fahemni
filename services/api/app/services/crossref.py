
import re

import httpx
from urllib.parse import quote
from app.services.duplicates import normalize_doi


CROSSREF_API = "https://api.crossref.org/works"


class CrossrefError(Exception):
    pass


async def lookup_doi(doi: str) -> dict:
    """Retrieve paper metadata from Crossref using a DOI."""

    doi = normalize_doi(doi)

    if not re.fullmatch(r"10\.\d{4,9}/\S+", doi, re.IGNORECASE):
        raise ValueError("Invalid DOI")

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                f"{CROSSREF_API}/{quote(doi, safe='/')}",
                headers={"User-Agent": "Fahemni/0.1 (research assistant)"},
            )
            response.raise_for_status()

    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            raise CrossrefError("Paper not found") from exc
        raise CrossrefError("Crossref request failed") from exc

    except httpx.RequestError as exc:
        raise CrossrefError("Could not connect to Crossref") from exc

    try:
        paper = response.json()["message"]
        published = paper.get("published", {}).get("date-parts", [[]])

        return {
            "doi": paper.get("DOI", doi),
            "title": paper.get("title", [""])[0],
            "authors": [
                " ".join(
                    part for part in (
                        author.get("given", ""),
                        author.get("family", ""),
                    )
                    if part
                )
                for author in paper.get("author", [])
            ],
            "publication_date": published[0] if published else [],
            "url": paper.get("URL"),
            "pdf_url": next((link.get("URL") for link in paper.get("link", [])
                             if link.get("content-type") == "application/pdf"), None),
        }

    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise CrossrefError("Invalid Crossref response") from exc
