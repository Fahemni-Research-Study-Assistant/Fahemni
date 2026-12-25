"""Persistence contracts; synthesis and queue dispatch belong to #17/#18/#20."""

import json
from typing import Annotated, Literal

from pydantic import Field, JsonValue, StringConstraints, field_validator, model_validator

from app.workflow_schemas import Contract, Name, Natural, OwnedWrite, Positive

LongText = Annotated[str, StringConstraints(min_length=1, max_length=200000)]


class SourceSlice(Contract):
    # Same source shape as Wesal's /papers/{paper_id}/audio-source response.
    page_number: Positive
    source_id: Name
    start_offset: Natural
    end_offset: Positive

    @model_validator(mode="after")
    def ordered(self):
        if self.end_offset <= self.start_offset:
            raise ValueError("end_offset must be greater than start_offset.")
        return self


class AudioWrite(Contract):
    request_key: Name
    kind: Literal["read_aloud", "podcast"]
    podcast_mode: Name | None = None
    source_kind: Literal["selection", "section", "paper"]
    text: LongText
    sources: list[SourceSlice] = Field(min_length=1, max_length=500)
    generation: dict[str, JsonValue] = Field(default_factory=dict)

    @field_validator("generation")
    @classmethod
    def bounded_metadata(cls, value):
        if len(json.dumps(value, allow_nan=False).encode()) > 16384:
            raise ValueError("Generation metadata exceeds 16 KiB.")
        return value

    @model_validator(mode="after")
    def consistent(self):
        if (self.kind == "podcast") != (self.podcast_mode is not None):
            raise ValueError("Only podcasts require podcast_mode.")
        if self.source_kind == "selection" and len(self.sources) != 1:
            raise ValueError("A selection must stay in one page slice.")
        return self


class TranscriptEvidence(Contract):
    source_position: Natural
    quote: Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=500)]


class TranscriptSegment(Contract):
    text: LongText
    source_positions: list[Natural] = Field(min_length=1, max_length=500)
    evidence: list[TranscriptEvidence] = Field(default_factory=list, max_length=4)
    start_ms: Natural | None = None
    end_ms: Positive | None = None

    @model_validator(mode="after")
    def valid(self):
        if not self.text.strip():
            raise ValueError("Segment text must not be blank.")
        if len(set(self.source_positions)) != len(self.source_positions):
            raise ValueError("Duplicate source positions.")
        if (self.start_ms is None) != (self.end_ms is None):
            raise ValueError("Provide both timing values or neither.")
        if self.start_ms is not None and self.end_ms <= self.start_ms:
            raise ValueError("Invalid segment timing.")
        return self


class AudioComplete(OwnedWrite):
    transcript: LongText
    segments: list[TranscriptSegment] = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def consistent(self):
        if self.transcript != "\n".join(segment.text for segment in self.segments):
            raise ValueError("Transcript must equal segment texts joined with a newline.")
        return self
