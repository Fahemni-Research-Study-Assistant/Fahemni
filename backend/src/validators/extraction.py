"""Versioned extraction contracts shared by the API and inference worker."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Evidence(Contract):
    paper_id: Text
    passage_id: Text
    page: Annotated[int, Field(strict=True, ge=1)]
    quote: Text


class ExtractedField(Contract):
    field_id: Text
    status: Literal["reported", "not_reported", "not_applicable", "needs_review"]
    value: Text | None = None
    evidence: list[Evidence] = Field(default_factory=list)
    reason: Text | None = None

    @model_validator(mode="after")
    def check_status(self):
        if self.status == "reported" and (self.value is None or not self.evidence):
            raise ValueError("reported values require a value and supporting evidence")
        if self.status != "reported" and self.value is not None:
            raise ValueError("unconfirmed values must not be presented as reported facts")
        if self.status != "reported" and self.reason is None:
            raise ValueError("missing or review results require a reason")
        return self


class PaperExtraction(Contract):
    schema_version: Literal["1.0"] = "1.0"
    paper_id: Text
    fields: list[ExtractedField]

    @model_validator(mode="after")
    def check_fields(self):
        ids = [field.field_id for field in self.fields]
        if len(ids) != len(set(ids)):
            raise ValueError("field IDs must be unique within a paper")
        if any(e.paper_id != self.paper_id for f in self.fields for e in f.evidence):
            raise ValueError("evidence must belong to the extracted paper")
        return self
