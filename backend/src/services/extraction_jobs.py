

from backend.src.validators.extraction import PaperExtraction


def demo_extraction(paper_id: str) -> dict:
    """Validate a synthetic result to demonstrate a background job."""
    result = PaperExtraction.model_validate(
        {
            "paper_id": paper_id,
            "fields": [
                {
                    "field_id": "method",
                    "status": "reported",
                    "value": "Example method",
                    "evidence": [
                        {
                            "paper_id": paper_id,
                            "passage_id": "demo-passage-1",
                            "page": 1,
                            "quote": "This synthetic example uses Example method.",
                        }
                    ],
                }
            ],
        }
    )
    return result.model_dump(mode="json")
