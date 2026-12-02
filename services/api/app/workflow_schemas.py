"""Stable storage/worker contracts for issue #14."""

import json
import re
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20000)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Natural = Annotated[int, Field(strict=True, ge=0)]
Positive = Annotated[int, Field(strict=True, ge=1)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class CollectionWrite(Contract):
    name: Name
    description: Text | None = None


class MembersWrite(Contract):
    paper_ids: list[UUID] = Field(min_length=1, max_length=500)

    @field_validator("paper_ids")
    @classmethod
    def unique(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("Duplicate paper IDs.")
        return value


class Evidence(Contract):
    paper_id: UUID
    passage_id: UUID
    page: Positive
    quote: Text


class FieldValue(Contract):
    field_id: Name
    status: Literal["reported", "not_reported", "not_applicable", "needs_review"]
    value: Text | None = None
    evidence: list[Evidence] = Field(default_factory=list, max_length=100)
    reason: Text | None = None

    @model_validator(mode="after")
    def valid_status(self):
        if self.status == "reported" and (self.value is None or not self.evidence):
            raise ValueError("Reported values require a value and evidence.")
        if self.status != "reported" and (self.value is not None or self.reason is None):
            raise ValueError("Unreported/review fields require a reason and no value.")
        return self


class ExtractionWrite(Contract):
    schema_version: Literal["1.0"] = "1.0"
    paper_id: UUID
    fields: list[FieldValue] = Field(min_length=1, max_length=200)
    model: Name | None = None
    prompt_version: Name | None = None

    @model_validator(mode="after")
    def consistent(self):
        keys = [item.field_id for item in self.fields]
        if len(keys) != len(set(keys)):
            raise ValueError("Duplicate field IDs.")
        if any(e.paper_id != self.paper_id for f in self.fields for e in f.evidence):
            raise ValueError("Evidence must belong to the extracted paper.")
        return self


class CorrectionWrite(FieldValue):
    expected_version: Positive
    review_state: Literal["accepted", "corrected"] = "corrected"
    change_reason: Text
    actor: Name = "manual-review"


class RequestedField(Contract):
    field_id: Name
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]

    @field_validator("field_id")
    @classmethod
    def base_role(cls, value):
        if re.match(r"^exp\d+\.", value):
            raise ValueError(
                "Batch fields use base roles; exp<N>. prefixes belong to extracted output."
            )
        return value


class BatchWrite(MembersWrite):
    request_key: Name
    # The worker extracts all requested roles in one call to keep experiments linked.
    # ExtractionWrite keeps its separate 200-result limit for multiple experiments.
    fields: list[RequestedField] = Field(min_length=1, max_length=8)

    @field_validator("fields")
    @classmethod
    def unique_fields(cls, value):
        keys = [item.field_id for item in value]
        if len(keys) != len(set(keys)):
            raise ValueError("Requested field IDs must be unique.")
        return value


class ClaimWrite(Contract):
    lease_seconds: Annotated[int, Field(strict=True, ge=30, le=3600)] = 300
    worker_job_id: Name | None = None


class OwnedWrite(Contract):
    owner_token: UUID
    expected_revision: Natural


class CheckpointWrite(OwnedWrite):
    cursor: dict
    lease_seconds: Annotated[int, Field(strict=True, ge=30, le=3600)] = 300

    @field_validator("cursor")
    @classmethod
    def bounded_cursor(cls, value):
        encoded = json.dumps(value, allow_nan=False).encode()
        if len(encoded) > 32768:
            raise ValueError("Checkpoint exceeds 32 KiB.")
        return value


class ExtractionComplete(OwnedWrite):
    extraction: ExtractionWrite


class FailWrite(OwnedWrite):
    error_message: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
    ]


class RetryWrite(Contract):
    expected_revision: Natural
