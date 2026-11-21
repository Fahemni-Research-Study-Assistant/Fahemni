import pytest
from pydantic import ValidationError

from backend.src.services.extraction_jobs import demo_extraction
from backend.src.services.job_queue import enqueue_demo
from backend.src.validators.extraction import PaperExtraction


def test_demo_returns_valid_result():
    result = PaperExtraction.model_validate(demo_extraction("synthetic-paper"))
    assert result.paper_id == "synthetic-paper"
    assert result.fields[0].evidence[0].paper_id == "synthetic-paper"


def test_invalid_demo_id_fails_validation():
    with pytest.raises(ValidationError):
        demo_extraction("")


def test_blank_submission_rejected_before_redis():
    with pytest.raises(ValueError):
        enqueue_demo(" ")
