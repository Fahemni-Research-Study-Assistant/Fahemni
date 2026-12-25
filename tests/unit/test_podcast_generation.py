"""Week 4 podcast modes, source grounding, and model-settings regression tests."""

import os
from uuid import uuid4

import pytest
from app.audio_podcast import (
    PodcastGenerationError,
    PodcastScriptRequest,
    build_podcast_script,
)

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.routers import podcast as podcast_router

PAPER_ID = str(uuid4())
PASSAGE_ID = str(uuid4())
SOURCE_TEXT = (
    "The study evaluated a retrieval system on 120 research questions. "
    "The proposed method improved recall compared with the baseline. "
    "The authors report that the evaluation was limited to one dataset."
)
PAPER = {
    "paper_id": PAPER_ID,
    "filename": "synthetic.pdf",
    "title": "A Synthetic Retrieval Study",
    "page_count": 1,
    "passages": [
        {
            "passage_id": PASSAGE_ID,
            "passage_number": 1,
            "page_number": 1,
            "source_id": f"{PAPER_ID}:p1",
            "text": SOURCE_TEXT,
            "section_title": "Results",
        }
    ],
}


class FakeModel:
    model_name = "qwen2.5:3b"
    num_ctx = 4096
    temperature = 0.2

    def __init__(self, reply=None):
        self.reply = reply
        self.calls = []

    def chat_json(self, system, user, schema):
        self.calls.append((system, user, schema))
        if (
            "limited to one dataset" in user
            and self.reply
            and set(self.reply) == {"opening", "explanation"}
        ):
            return {
                "opening": "How did recall change?"
                if "Host asks" in user
                else "Recall improved against the baseline.",
                "explanation": "The evaluation was limited to a single dataset.",
            }
        return self.reply


def reply_for(mode):
    return {
        "opening": "What retrieval system was evaluated?"
        if mode == "interview"
        else "The evaluation examined retrieval.",
        "explanation": "The retrieval system was tested using research questions.",
    }


@pytest.mark.parametrize("mode", ["two_host", "interview", "lecture"])
def test_three_podcast_modes_return_grounded_segments_and_model_metadata(mode):
    model = FakeModel(reply_for(mode))
    result = build_podcast_script(PAPER, PodcastScriptRequest(mode=mode), model)

    assert result["mode"] == mode
    assert result["generation"]["generation_strategy"] == "llm"
    assert len(result["segments"]) == 4
    assert [x["speaker_role"] for x in result["segments"]] == {
        "lecture": ["narrator"] * 2,
        "interview": ["host", "guest"],
        "two_host": ["host_a", "host_b"],
    }[mode] * 2
    assert result["transcript"].count("?") == (2 if mode == "interview" else 0)
    assert result["transcript"] == "\n".join(item["text"] for item in result["segments"])
    assert all(item["evidence"] for item in result["segments"])
    assert all(item["source_positions"] == [0] for item in result["segments"])
    assert result["sources"] == [
        {
            "position": 0,
            "passage_id": PASSAGE_ID,
            "page_number": 1,
            "source_id": f"{PAPER_ID}:p1",
            "start_offset": 0,
            "end_offset": len(SOURCE_TEXT),
        }
    ]
    assert result["generation"]["model"] == "qwen2.5:3b"
    assert result["generation"]["temperature"] == 0.2
    assert result["generation"]["num_ctx"] == 4096
    assert result["generation"]["prompt_version"] == "podcast-script-v6"
    assert len(result["generation"]["prompt_sha256"]) == 64
    assert len(result["generation"]["input_sha256"]) == 64
    assert "semantically entailed" in result["warnings"][-1]


def test_podcast_rejects_quote_not_present_in_its_cited_passage():
    reply = reply_for("lecture")
    reply["quote"] = "A completely invented result statement."
    result = build_podcast_script(PAPER, PodcastScriptRequest(mode="lecture"), FakeModel(reply))
    assert result["generation"]["generation_strategy"] == "extractive_fallback"
    assert result["generation"]["generation_attempts"] == 2
    assert all(e["quote"] in SOURCE_TEXT for s in result["segments"] for e in s["evidence"])


def test_podcast_rejects_unknown_passage_label():
    reply = reply_for("lecture")
    reply["passage_id"] = "P99"
    result = build_podcast_script(PAPER, PodcastScriptRequest(mode="lecture"), FakeModel(reply))
    assert result["generation"]["generation_strategy"] == "extractive_fallback"
    assert result["generation"]["generation_attempts"] == 2
    assert all(e["quote"] in SOURCE_TEXT for s in result["segments"] for e in s["evidence"])


def test_podcast_rejects_wrong_speaker_roles_for_mode():
    reply = reply_for("lecture")
    reply["speaker_role"] = "host"
    result = build_podcast_script(PAPER, PodcastScriptRequest(mode="lecture"), FakeModel(reply))
    assert result["generation"]["generation_strategy"] == "extractive_fallback"
    assert result["generation"]["generation_attempts"] == 2
    assert all(e["quote"] in SOURCE_TEXT for s in result["segments"] for e in s["evidence"])


def test_podcast_requires_readable_source_passages():
    paper = {**PAPER, "passages": []}
    with pytest.raises(PodcastGenerationError, match="no readable passages"):
        build_podcast_script(paper, PodcastScriptRequest(mode="lecture"), FakeModel())


def test_podcast_route_returns_script(monkeypatch):
    monkeypatch.setattr(podcast_router, "get_stored_paper", lambda db, paper_id: PAPER)
    result = podcast_router.generate_podcast_script(
        paper_id=__import__("uuid").UUID(PAPER_ID),
        request=PodcastScriptRequest(mode="lecture", duration_minutes=5),
        db=None,
        model=FakeModel(reply_for("lecture")),
    )
    assert result["mode"] == "lecture"
    assert result["generation"]["provider"] == "ollama"


def test_completed_podcast_transcript_requires_quotes_from_each_source_snapshot():
    from types import SimpleNamespace

    from app.audio_schemas import TranscriptEvidence, TranscriptSegment
    from app.services.audio_store import validate_transcript_evidence

    source = SimpleNamespace(
        passage_id=PASSAGE_ID,
        page_number=1,
        text=SOURCE_TEXT,
    )
    segment = TranscriptSegment(
        text="The study evaluated a retrieval system on research questions.",
        source_positions=[0],
        evidence=[
            TranscriptEvidence(
                source_position=0,
                quote="The study evaluated a retrieval system",
            )
        ],
    )
    validate_transcript_evidence("podcast", [segment], [source])


def test_completed_podcast_transcript_rejects_missing_or_unrelated_evidence():
    from types import SimpleNamespace

    from app.audio_schemas import TranscriptEvidence, TranscriptSegment
    from app.services.audio_store import validate_transcript_evidence
    from fastapi import HTTPException

    source = SimpleNamespace(passage_id=PASSAGE_ID, page_number=1, text=SOURCE_TEXT)
    missing = TranscriptSegment(text="An unsupported spoken statement.", source_positions=[0])
    with pytest.raises(HTTPException, match="requires source evidence"):
        validate_transcript_evidence("podcast", [missing], [source])

    unrelated = TranscriptSegment(
        text="A statement with evidence attached.",
        source_positions=[0],
        evidence=[
            TranscriptEvidence(
                source_position=1,
                quote="The study evaluated a retrieval system",
            )
        ],
    )
    with pytest.raises(HTTPException, match="unrelated source position"):
        validate_transcript_evidence("podcast", [unrelated], [source])

    invented = TranscriptSegment(
        text="A statement with fabricated evidence.",
        source_positions=[0],
        evidence=[TranscriptEvidence(source_position=0, quote="An invented experimental result")],
    )
    with pytest.raises(HTTPException, match="not present"):
        validate_transcript_evidence("podcast", [invented], [source])


def test_read_aloud_transcript_does_not_require_quote_evidence():
    from types import SimpleNamespace

    from app.audio_schemas import TranscriptSegment
    from app.services.audio_store import validate_transcript_evidence

    segment = TranscriptSegment(text="Read the exact source text aloud.", source_positions=[0])
    source = SimpleNamespace(passage_id=PASSAGE_ID, page_number=1, text=SOURCE_TEXT)
    validate_transcript_evidence("read_aloud", [segment], [source])


def test_ollama_client_sends_configured_temperature_and_context():
    from app.llm.ollama import OllamaClient

    class Response:
        status_code = 200
        is_error = False

        @staticmethod
        def json():
            return {"message": {"content": '{"ok": true}'}}

    class HttpClient:
        def __init__(self):
            self.payload = None

        def post(self, url, json):
            self.payload = json
            return Response()

    http = HttpClient()
    client = OllamaClient(model="qwen2.5:3b", num_ctx=4096, temperature=0.35, client=http)
    assert client.chat_json("system", "user", {"type": "object"}) == {"ok": True}
    assert http.payload["options"] == {"temperature": 0.35, "num_ctx": 4096}


def test_ollama_client_rejects_out_of_range_temperature():
    from app.llm.ollama import LLMConfigError, OllamaClient

    with pytest.raises(LLMConfigError, match="between 0 and 2"):
        OllamaClient(temperature=2.1)


def test_podcast_model_uses_configured_temperature(monkeypatch):
    monkeypatch.setenv("PODCAST_TEMPERATURE", "0.65")
    model = podcast_router.get_podcast_model()
    try:
        assert model.temperature == 0.65
    finally:
        model.client.close()


def test_podcast_model_rejects_invalid_temperature(monkeypatch):
    from fastapi import HTTPException

    monkeypatch.setenv("PODCAST_TEMPERATURE", "3.0")
    with pytest.raises(HTTPException) as error:
        podcast_router.get_podcast_model()
    assert error.value.status_code == 500


def test_podcast_request_rejects_unknown_mode():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        PodcastScriptRequest(mode="roundtable")


def test_quality_retry_recovers_repeated_sentence():
    bad = reply_for("lecture")
    bad["explanation"] = bad["opening"]
    model = FakeModel(bad)
    original = model.chat_json

    def respond(system, user, schema):
        if model.calls:
            model.reply = reply_for("lecture")
        return original(system, user, schema)

    model.chat_json = respond
    result = build_podcast_script(PAPER, PodcastScriptRequest(mode="lecture"), model)
    assert result["generation"]["generation_attempts"] == 2
    assert result["generation"]["word_count"] == len(result["transcript"].split())
    assert any("outside the target range" in warning for warning in result["warnings"])
    assert "repeated sentence" in model.calls[1][1]


def test_quality_retry_is_bounded_for_unfinished_sentence():
    reply = reply_for("lecture")
    reply["opening"] = "The retrieval system is able to"
    model = FakeModel(reply)
    result = build_podcast_script(PAPER, PodcastScriptRequest(mode="lecture"), model)
    assert len(model.calls) == 2
    assert result["generation"]["generation_strategy"] == "extractive_fallback"
    assert SOURCE_TEXT.split(". ")[0] in result["transcript"]


@pytest.mark.parametrize("mode", ["two_host", "interview", "lecture"])
def test_repeated_output_uses_grounded_fallback(mode):
    reply = reply_for(mode)
    reply["explanation"] = reply["opening"]
    result = build_podcast_script(PAPER, PodcastScriptRequest(mode=mode), FakeModel(reply))
    assert result["generation"]["generation_strategy"] == "extractive_fallback"
    assert all(e["quote"] in SOURCE_TEXT for s in result["segments"] for e in s["evidence"])
    assert len(result["segments"]) >= 4


def test_noisy_document_fallback_covers_pages_and_distinguishes_modes():
    passages = []
    for page in range(1, 34):
        passages.append(
            {
                **PAPER["passages"][0],
                "passage_id": str(uuid4()),
                "page_number": page,
                "passage_number": page,
                "source_id": f"{PAPER_ID}:p{page}",
                "text": f"Structure of the NV center\n{page}\nAuthor | University\nDr.\nThe study evaluated a retrieval system on {page} research questions.\n"
                f"The method improved recall compared with baseline number {page}.",
            }
        )
    paper = {**PAPER, "passages": passages}
    transcripts = set()
    for mode in ("two_host", "interview", "lecture"):
        reply = reply_for(mode)
        reply["quote"] = "A completely invented result statement."
        result = build_podcast_script(
            paper, PodcastScriptRequest(mode=mode, duration_minutes=3), FakeModel(reply)
        )
        assert result["generation"]["generation_strategy"] == "extractive_fallback"
        assert "University" not in result["transcript"]
        assert "Dr." not in result["transcript"]
        assert len(result["sources"]) > 8
        transcripts.add(result["transcript"])
    assert len(transcripts) == 3


@pytest.mark.parametrize(
    "reply,reason",
    [
        ({"opening": "Missing the explanation."}, "structure"),
        (
            {
                "opening": "The retrieval evaluation used 12.0% of questions.",
                "explanation": "Recall improved.",
            },
            "numerical",
        ),
        (
            {
                "opening": "The retrieval system was tested.",
                "explanation": "A telescope measures starlight.",
            },
            "evidence terms",
        ),
    ],
)
def test_invalid_sections_are_diagnosed(reply, reason):
    result = build_podcast_script(PAPER, PodcastScriptRequest(mode="lecture"), FakeModel(reply))
    assert result["generation"]["generation_strategy"] == "extractive_fallback"
    assert sum(reason in message for message in result["warnings"]) == 2
    assert "120 research questions" in result["transcript"]


@pytest.mark.parametrize("mode", ["lecture", "two_host", "interview"])
def test_research_pdf_duration_and_audio_evidence(mode):
    from pathlib import Path
    from types import SimpleNamespace

    import pymupdf
    from app.audio_schemas import TranscriptSegment
    from app.services.audio_store import validate_transcript_evidence

    path = (
        Path(__file__).resolve().parents[2] / "services/api/tests/fixtures/sample_concept_paper.pdf"
    )
    with pymupdf.open(path) as doc:
        passages = [
            dict(PAPER["passages"][0], text=page.get_text(), page_number=i, passage_id=str(uuid4()))
            for i, page in enumerate(doc, 1)
        ]
    result = build_podcast_script(
        dict(PAPER, passages=passages),
        PodcastScriptRequest(mode=mode, duration_minutes=3),
        FakeModel({}),
    )
    assert 337 <= result["generation"]["word_count"] <= 562
    assert result["generation"]["generation_strategy"] == "extractive_fallback"
    segments = [
        TranscriptSegment(
            text=s["text"],
            source_positions=s["source_positions"],
            evidence=[
                {"source_position": e["source_position"], "quote": e["quote"]}
                for e in s["evidence"]
            ],
        )
        for s in result["segments"]
    ]
    validate_transcript_evidence("podcast", segments, [SimpleNamespace(**p) for p in passages])


def test_numerical_bindings_are_immutable_across_pdf_lines():
    source = (
        "The baseline reached 84.1% accuracy on the review dataset.\n"
        "The proposed classifier reached 90.3% accuracy on the same dataset. "
        "The researchers used a learning rate of 0.001 and a batch\nsize of 32. "
        "Training required 1,200 examples and a temperature of -2.5 degrees."
    )
    paper = dict(PAPER, passages=[dict(PAPER["passages"][0], text=source)])
    result = build_podcast_script(
        paper,
        PodcastScriptRequest(mode="lecture"),
        FakeModel(
            {
                "opening": "The baseline reached 90.3% accuracy on the review dataset.",
                "explanation": "The classifier reached 84.1% accuracy.",
            }
        ),
    )
    assert any("numerical" in warning for warning in result["warnings"])
    assert result["generation"]["generation_strategy"] == "extractive_fallback"
    assert " ".join(source.split()) in " ".join(result["transcript"].split())


def test_short_questions_cannot_repeat():
    from app.audio_podcast import DraftEvidence, DraftSegment, _validate_script_quality

    question = DraftSegment(
        speaker_role="host",
        text="Why retrieval?",
        evidence=[DraftEvidence(passage_id="P1", quote=SOURCE_TEXT)],
    )
    with pytest.raises(PodcastGenerationError, match="repeated"):
        _validate_script_quality([question, question])


def test_generated_sections_meet_duration_on_wrapped_research_prose():
    from pathlib import Path

    import pymupdf

    class LectureModel(FakeModel):
        def chat_json(self, system, user, schema):
            self.calls.append(user)
            lead, *details = user.split("Evidence:\n")[-1].splitlines()
            return {
                "opening": "Let's consider this idea. " + lead if len(self.calls) == 1 else lead,
                "explanation": " ".join(details),
            }

    path = (
        Path(__file__).resolve().parents[2] / "services/api/tests/fixtures/sample_concept_paper.pdf"
    )
    with pymupdf.open(path) as doc:
        passages = [
            dict(PAPER["passages"][0], text=page.get_text(), page_number=i, passage_id=str(uuid4()))
            for i, page in enumerate(doc, 1)
        ]
    model = LectureModel()
    result = build_podcast_script(
        dict(PAPER, passages=passages),
        PodcastScriptRequest(mode="lecture", duration_minutes=3),
        model,
    )
    assert result["generation"]["generation_strategy"] == "llm"
    assert len(model.calls) == 6
    assert 337 <= result["generation"]["word_count"] <= 562


@pytest.mark.parametrize('source,claim', [
    ('The retrieval system improved recall.', 'The retrieval system failed to improve recall.'),
    ('The retrieval system improved recall.', 'The retrieval system reduced recall.'),
    ('The retrieval system did not improve recall.', 'The retrieval system improved recall.'),
])
def test_contradictory_result_polarity(source, claim):
    from app.audio_podcast import DraftEvidence, _check_polarity

    with pytest.raises(PodcastGenerationError, match='contradictory'):
        _check_polarity(claim, [DraftEvidence(passage_id='P1', quote=source)])


def test_consistent_result_polarity():
    from app.audio_podcast import DraftEvidence, _check_polarity

    _check_polarity('Recall increased for the retrieval system.', [
        DraftEvidence(passage_id='P1', quote='The retrieval system improved recall.')])


def test_contradiction_triggers_fallback():
    paper = dict(PAPER, passages=[dict(PAPER['passages'][0], text='The retrieval system improved recall. The retrieval system was evaluated.')])
    result = build_podcast_script(paper, PodcastScriptRequest(mode='lecture'), FakeModel({
        'opening': 'The retrieval system failed to improve recall.',
        'explanation': 'The retrieval system was evaluated.'}))
    assert result['generation']['generation_strategy'] == 'extractive_fallback'
    assert any('contradictory' in warning for warning in result['warnings'])


@pytest.mark.parametrize('mode', ['lecture', 'interview', 'two_host'])
def test_small_context_bounds_every_call(mode):
    from app.concepts.prompt import prompt_char_budget

    model = FakeModel({})
    model.num_ctx = 3500
    build_podcast_script(PAPER, PodcastScriptRequest(mode=mode), model)
    assert model.calls
    assert all(len(system) + len(user) <= prompt_char_budget(model.num_ctx)
               for system, user, _ in model.calls)


def test_oversized_prompt_uses_fallback_without_call(monkeypatch):
    monkeypatch.setattr('app.audio_podcast.prompt_char_budget', lambda _: 100)
    model = FakeModel({})
    result = build_podcast_script(PAPER, PodcastScriptRequest(mode='lecture'), model)
    assert not model.calls
    assert result['generation']['generation_strategy'] == 'extractive_fallback'
    assert any('budget exceeded' in warning for warning in result['warnings'])
