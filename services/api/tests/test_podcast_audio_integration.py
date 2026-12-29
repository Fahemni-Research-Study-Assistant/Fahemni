"""Three podcast modes from saved script to audio bytes; no models downloaded."""

import hashlib
import io
import shutil
import subprocess
import wave
from contextlib import contextmanager
from copy import deepcopy
from uuid import uuid4

import pytest
from app.audio import dispatch, worker
from app.audio.piper_synth import PiperSynthesizer
from app.audio.podcast_plan import podcast_segments
from app.audio.synth import AudioInput, FakeSynthesizer
from app.models import Paper, Passage

ROLES = {
    "two_host": ["host_a", "host_b", "host_a", "host_b"],
    "interview": ["host", "guest", "host", "guest"],
    "lecture": ["narrator"] * 4,
}
TEXT = "Gradient descent lowers the loss. The learning rate determines each step."
QUOTE = "Gradient descent lowers the loss."


def make_script(mode, paper_id="paper", passage_id="passage", source_id="source"):
    source = {
        "position": 0,
        "passage_id": passage_id,
        "page_number": 1,
        "source_id": source_id,
        "start_offset": 0,
        "end_offset": len(TEXT),
    }
    segments = [
        {
            "speaker_role": role,
            "text": f"Research turn number {n + 1}.",
            "source_positions": [0],
            "evidence": [
                {
                    "paper_id": paper_id,
                    "passage_id": passage_id,
                    "page_number": 1,
                    "source_id": source_id,
                    "quote": QUOTE,
                    "source_position": 0,
                }
            ],
        }
        for n, role in enumerate(ROLES[mode])
    ]
    return {
        "schema_version": "1.0",
        "paper_id": paper_id,
        "mode": mode,
        "title": "Synthetic podcast",
        "segments": segments,
        "transcript": "\n".join(item["text"] for item in segments),
        "sources": [source],
        "warnings": ["Synthetic fixture; no model used."],
        "generation": {
            "provider": "ollama",
            "model": "mock-model",
            "temperature": 0.2,
            "num_ctx": 4096,
            "prompt_version": "test",
            "prompt_sha256": "0" * 64,
            "input_sha256": hashlib.sha256(TEXT.encode()).hexdigest(),
            "duration_minutes_requested": 3,
            "passages_available": 1,
            "passages_sent": 1,
            "passages_skipped": 0,
            "passages_truncated": 0,
            "prompt_characters": 30,
            "generation_seconds": 0,
            "word_count": 20,
            "estimated_duration_minutes": 0.2,
            "generation_attempts": 1,
            "generation_strategy": "llm",
        },
    }


@pytest.fixture
def saved_input(db):
    paper = Paper(filename="podcast-fixture.pdf", page_count=1)
    db.add(paper)
    db.flush()
    page = Passage(
        paper_id=paper.paper_id,
        passage_number=1,
        page_number=1,
        source_id=f"{paper.paper_id}:p1",
        text=TEXT,
    )
    db.add(page)
    db.flush()
    db.commit()
    return str(paper.paper_id), str(page.passage_id), page.source_id


def payload(mode, saved_input):
    script = make_script(mode, *saved_input)
    source = {
        key: value
        for key, value in script["sources"][0].items()
        if key not in ("position", "passage_id")
    }
    return {
        "request_key": uuid4().hex,
        "kind": "podcast",
        "podcast_mode": mode,
        "source_kind": "paper",
        "text": TEXT,
        "sources": [source],
        "generation": {"podcast_script": script},
    }


@pytest.mark.parametrize("mode", ROLES)
def test_saved_script_dispatch_completion_and_range(client, db, saved_input, monkeypatch, mode):
    paper_id = saved_input[0]
    body = payload(mode, saved_input)
    route = f"/papers/{paper_id}/audio-records"
    created = client.post(route, json=body)
    assert created.status_code == 201, created.text
    record = created.json()
    assert client.post(route, json=body).json()["audio_id"] == record["audio_id"]
    path = f"/audio-records/{record['audio_id']}"
    monkeypatch.setattr(dispatch, "enqueue_audio", lambda *_: "mock-rq-id")
    assert client.post(path + "/run").json()["enqueued"]

    @contextmanager
    def session():
        yield db

    outcome = worker.run_audio_job(
        record["job_id"], FakeSynthesizer(), session, sleep=lambda _: None
    )
    assert outcome["status"] == "finished", outcome
    result = client.get(path).json()
    expected = podcast_segments(AudioInput("podcast", mode, TEXT, [TEXT], body["generation"]))
    assert [item["text"] for item in result["segments"]] == [item["text"] for item in expected]
    assert result["transcript"] != TEXT
    assert all(item["evidence"][0]["quote"] == QUOTE for item in result["segments"])
    assert result["generation"]["podcast_script"] == body["generation"]["podcast_script"]
    assert result["job"]["cursor"]["synthesizer"] == "fake-silent"
    assert client.get(path + "/progress").json()["percent"] == 100
    assert client.get(route).json()[0]["audio_id"] == record["audio_id"]
    partial = client.get(path + "/content", headers={"Range": "bytes=0-11"})
    assert partial.status_code == 206
    assert partial.content.startswith(b"RIFF")
    with wave.open(io.BytesIO(client.get(path + "/content").content)) as wav:
        assert wav.getnframes() > 0


@pytest.mark.parametrize(
    "mutation", ["paper", "mode", "source", "quote", "role", "text", "position"]
)
def test_invalid_script_does_not_create_audio(client, saved_input, mutation):
    body = payload("interview", saved_input)
    script = body["generation"]["podcast_script"]
    if mutation == "paper":
        script["paper_id"] = "different-paper"
        for turn in script["segments"]:
            turn["evidence"][0]["paper_id"] = "different-paper"
    elif mutation == "mode":
        script["mode"] = "lecture"
    elif mutation == "source":
        script["sources"][0]["passage_id"] = "different-passage"
    elif mutation == "quote":
        script["segments"][0]["evidence"][0]["quote"] = "Gradient descent raises the loss."
    elif mutation == "role":
        script["segments"][0]["speaker_role"] = "narrator"
    elif mutation == "text":
        body["text"] = "Changed source text."
    elif mutation == "position":
        script["segments"][0]["source_positions"] = [9]
    route = f"/papers/{saved_input[0]}/audio-records"
    assert client.post(route, json=body).status_code == 422
    assert client.get(route).json() == []


class StubVoice:
    def __init__(self):
        self.spoken = []

    def synthesize_wav(self, text, output):
        self.spoken.append(text)
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(16000)
        output.writeframes(b"\0\0" * 16000)


@pytest.mark.parametrize("mode", ROLES)
def test_piper_speaks_script_not_source_and_preserves_evidence(monkeypatch, mode):
    script = make_script(mode)
    request = AudioInput("podcast", mode, TEXT, [TEXT], {"podcast_script": script})
    engine, voice = PiperSynthesizer("unused"), StubVoice()
    monkeypatch.setattr(engine, "_load_voice", lambda: voice)
    monkeypatch.setattr("app.audio.piper_synth.shutil.which", lambda _: "mock-ffmpeg")

    def encode(command, **_kwargs):
        from pathlib import Path

        Path(command[-1]).write_bytes(b"ID3mock")
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr("app.audio.piper_synth.subprocess.run", encode)
    progress = []
    result = engine.synthesize(request, lambda done, total: progress.append((done, total)))
    assert result.media_type == "audio/mpeg"
    assert voice.spoken == [item["text"] for item in result.segments]
    assert TEXT not in voice.spoken
    # One second of speech and a short pause per turn; no pause after the last one.
    assert [item["start_ms"] for item in result.segments] == [0, 1400, 2800, 4200]
    assert result.segments[-1]["end_ms"] == 5200
    assert progress == [(0, 4), (1, 4), (2, 4), (3, 4), (4, 4)]
    assert all(
        item["evidence"] == [{"source_position": 0, "quote": QUOTE}] for item in result.segments
    )


@pytest.mark.parametrize("mode", ROLES)
def test_two_voices_share_the_turns_without_announcing_speakers(monkeypatch, mode):
    request = AudioInput("podcast", mode, TEXT, [TEXT], {"podcast_script": make_script(mode)})
    engine = PiperSynthesizer("first", "second")
    first, second = StubVoice(), StubVoice()
    monkeypatch.setattr(engine, "_load_voice", lambda: first)
    monkeypatch.setattr(engine.second, "_load_voice", lambda: second)
    monkeypatch.setattr("app.audio.piper_synth.shutil.which", lambda _: "mock-ffmpeg")

    def encode(command, **_kwargs):
        from pathlib import Path

        Path(command[-1]).write_bytes(b"ID3mock")

    monkeypatch.setattr("app.audio.piper_synth.subprocess.run", encode)
    result = engine.synthesize(request, lambda *_: None)
    turns = [f"Research turn number {n}." for n in (1, 2, 3, 4)]
    assert [item["text"] for item in result.segments] == turns
    assert first.spoken == (turns if mode == "lecture" else turns[::2])
    assert second.spoken == ([] if mode == "lecture" else turns[1::2])


@pytest.mark.parametrize("change", [None, "text", "mixed labels"])
def test_a_two_voice_recording_is_saved_only_with_the_script_text(
    client, db, saved_input, monkeypatch, change
):
    class TwoVoices(FakeSynthesizer):
        def synthesize(self, request, progress):
            result = super().synthesize(request, progress)
            for segment, turn in zip(
                result.segments, podcast_segments(request, announce_speakers=False), strict=True
            ):
                segment["text"] = turn["text"]
            if change == "text":
                result.segments[1]["text"] = "Something the script does not say."
            elif change == "mixed labels":
                result.segments[1]["text"] = "Host B. " + result.segments[1]["text"]
            return result

    body = payload("two_host", saved_input)
    record = client.post(f"/papers/{saved_input[0]}/audio-records", json=body).json()

    @contextmanager
    def session():
        yield db

    outcome = worker.run_audio_job(record["job_id"], TwoVoices(), session, sleep=lambda _: None)
    assert outcome["status"] == ("failed" if change else "finished"), outcome
    if not change:
        saved = client.get(f"/audio-records/{record['audio_id']}").json()
        assert saved["segments"][0]["text"] == "Research turn number 1."


def test_second_voice_is_optional(monkeypatch):
    from app.audio.piper_synth import create_synthesizer

    monkeypatch.setenv("PIPER_SECOND_MODEL_PATH", "")
    assert create_synthesizer().second is None
    monkeypatch.setenv("PIPER_SECOND_MODEL_PATH", "/voices/joe.onnx")
    assert create_synthesizer().second.model_path.name == "joe.onnx"


@pytest.fixture
def ask(client, saved_input):
    """Ask about a saved podcast; the model's reply is given by the test."""
    from app.main import app
    from app.routers.podcast import get_podcast_model

    body = payload("two_host", saved_input)
    audio_id = client.post(f"/papers/{saved_input[0]}/audio-records", json=body).json()["audio_id"]

    def send(reply, question="What lowers the loss?", **extra):
        class Model:
            prompts = []

            def chat_json(self, system, user, schema, **_):
                self.prompts.append(user)
                if isinstance(reply, Exception):
                    raise reply
                return reply

        model = Model()
        app.dependency_overrides[get_podcast_model] = lambda: model
        response = client.post(f"/audio-records/{audio_id}/ask", json={"question": question, **extra})
        return response, model.prompts

    yield send
    app.dependency_overrides.pop(get_podcast_model, None)


def test_a_listener_question_is_answered_from_the_paper(ask):
    reply = {"answered": True, "answer": "Gradient descent lowers it [1].", "sentences": [1]}
    response, prompts = ask(reply, position_ms=5000)
    assert response.status_code == 200, response.text
    assert response.json() == {
        "answered": True,
        "answer": "Gradient descent lowers it.",
        "sources": [{"page_number": 1, "quote": QUOTE}],
    }
    assert "Research turn number" in prompts[0]  # it knows what the listener just heard
    assert "The learning rate determines each step." in prompts[0]  # and the rest of the paper


@pytest.mark.parametrize(
    "reply",
    [
        {"answered": False, "answer": "I think it is five.", "sentences": []},
        {"answered": True, "answer": "Gradient descent lowers the loss by 40%.", "sentences": [1]},
        {"answered": True, "answer": "Telescopes measure starlight.", "sentences": [1]},
    ],
)
def test_an_answer_the_paper_does_not_support_is_not_given(ask, reply):
    response, _ = ask(reply)
    body = response.json()
    # The wrong answer is not shown; the sentences that match the question are.
    assert body["answered"] is False
    assert "not sure enough" in body["answer"]
    assert body["sources"] == [{"page_number": 1, "quote": QUOTE}]


def test_a_question_about_something_else_gets_no_sentences(ask):
    response, prompts = ask({"answered": False, "answer": "", "sentences": []}, "Who won the cup?")
    assert response.json() == {
        "answered": False,
        "answer": "The paper does not say enough to answer that.",
        "sources": [],
    }
    assert len(prompts) == 2  # it looks once more before giving up


SLEEP = [
    (1, "The investigators fitted graphical models to 16 sleep, activity and food variables."),
    (5, "They selected three sleep variables, five activity variables and eight dietary variables."),
    (8, "Imagine taking 16 sleep records from independent people."),
]


@pytest.mark.parametrize(
    "answer,cited,pages",
    [
        ("16", [2], [1]),  # a bare number is an answer, and the wrong citation is corrected
        ("They used 3 sleep variables.", [1], [5]),  # "three" is 3
        ("They used 23 sleep variables.", [2], []),  # the model's own sum
        ("Telescopes measure starlight.", [1], []),
    ],
)
def test_answers_are_matched_to_the_sentences_that_support_them(answer, cited, pages):
    from app.audio_ask import supporting_sentences

    found = supporting_sentences(answer, "How many sleep variables were fitted?", cited, SLEEP)
    assert [page for page, _ in found][:1] == pages


def test_a_bare_number_is_explained_with_the_sentence(ask):
    from app.audio_ask import supporting_sentences

    assert supporting_sentences("16", "How many sleep variables?", [], SLEEP)[0] == SLEEP[0]
    response, _ = ask({"answered": True, "answer": "The loss", "sentences": [1]})
    assert response.json()["answer"] == f"The loss. The paper says: {QUOTE}"


def test_a_definition_question_finds_where_the_term_is_introduced():
    from app.audio_ask import choose_sentences

    facts = [(n, f"The ODMR signal number {n} was recorded.") for n in range(1, 30)]
    facts.append((30, "We use a method called optically detected magnetic resonance (ODMR) in the lab."))
    assert choose_sentences("What is ODMR?", "", [], facts)[0][0] == 30


def test_a_question_without_a_topic_uses_only_the_part_being_played():
    from app.audio_ask import choose_sentences

    facts = [(1, QUOTE), (2, "Research turns include a learning rate discussion.")]
    heard = "Research turn number 1."
    assert choose_sentences("What does that mean?", heard, [(1, QUOTE)], facts) == [(1, QUOTE)]
    assert len(choose_sentences("What is the learning rate?", heard, [(1, QUOTE)], facts)) == 2


def test_ask_errors(ask, client):
    from app.llm.ollama import LLMUnavailableError

    assert ask(LLMUnavailableError("offline"))[0].status_code == 503
    assert ask({"wrong": 1})[0].status_code == 502
    assert ask({}, question="?")[0].status_code == 422
    assert client.post(f"/audio-records/{uuid4()}/ask", json={"question": "Why?"}).status_code == 404


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
    reason="Local FFmpeg/FFprobe not installed",
)
def test_actual_mp3_encoding_without_voice_weights(monkeypatch):
    request = AudioInput(
        "podcast", "lecture", TEXT, [TEXT], {"podcast_script": make_script("lecture")}
    )
    engine = PiperSynthesizer("unused")
    monkeypatch.setattr(engine, "_load_voice", StubVoice)
    result = engine.synthesize(request, lambda *_: None)
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_name",
            "-of",
            "default=nw=1",
            "-i",
            "pipe:0",
        ],
        input=result.audio,
        capture_output=True,
        check=True,
    )
    assert b"codec_name=mp3" in probe.stdout


def test_ordinary_generation_cap_still_applies(client, saved_input):
    body = payload("lecture", saved_input)
    body["generation"]["other"] = "x" * 17000
    assert client.post(f"/papers/{saved_input[0]}/audio-records", json=body).status_code == 422


def test_request_key_cannot_be_reused_with_another_script(client, saved_input):
    body = payload("lecture", saved_input)
    route = f"/papers/{saved_input[0]}/audio-records"
    assert client.post(route, json=body).status_code == 201
    other = deepcopy(body)
    other["generation"]["podcast_script"]["title"] = "Other title"
    assert client.post(route, json=other).status_code == 409


@pytest.mark.parametrize("mode", ROLES)
def test_script_endpoint_output_is_accepted_by_audio_persistence(client, saved_input, mode):
    from app.main import app
    from app.routers.podcast import get_podcast_model

    class OfflineModel:
        model_name = "offline-test"
        num_ctx = 4096
        temperature = 0.2

        def chat_json(self, system, user, schema, **_):
            return {}

    app.dependency_overrides[get_podcast_model] = OfflineModel
    try:
        route = f"/papers/{saved_input[0]}"
        response = client.post(
            route + "/podcast-script", json={"mode": mode, "duration_minutes": 3}
        )
        assert response.status_code == 200, response.text
        script = response.json()
        assert script["generation"]["generation_strategy"] == "extractive_fallback"
        body = payload(mode, saved_input)
        body["generation"]["podcast_script"] = script
        body["sources"] = [
            {k: v for k, v in source.items() if k not in ("position", "passage_id")}
            for source in script["sources"]
        ]
        result = client.post(route + "/audio-records", json=body)
        assert result.status_code == 201, result.text
    finally:
        app.dependency_overrides.pop(get_podcast_model, None)


def test_a_podcast_about_one_section_is_saved_with_only_that_section(client, saved_input):
    from app.main import app
    from app.routers.podcast import get_podcast_model

    class OfflineModel:
        model_name = "offline-test"
        num_ctx = 4096
        temperature = 0.2

        def chat_json(self, system, user, schema, **_):
            return {}

    paper_id, _, source_id = saved_input
    start = TEXT.index("The learning rate")
    part = {
        "page_number": 1, "source_id": source_id, "start_offset": start, "end_offset": len(TEXT),
    }
    app.dependency_overrides[get_podcast_model] = OfflineModel
    try:
        def write(**extra):
            return client.post(f"/papers/{paper_id}/podcast-script", json={"mode": "lecture", **extra})

        response = write(sources=[part], section="2 Learning rate")
        assert response.status_code == 200, response.text
        script = response.json()
        assert script["section"] == "2 Learning rate"
        assert "Gradient descent" not in script["transcript"]
        assert {k: script["sources"][0][k] for k in part} == part
        assert write(sources=[{**part, "end_offset": 9999}]).status_code == 422
        assert write(sources=[{**part, "source_id": "other"}]).status_code == 422
        assert write(sources=[part, part]).status_code == 422
        assert write(section="No sources").status_code == 422
    finally:
        app.dependency_overrides.pop(get_podcast_model, None)
    body = payload("lecture", saved_input) | {
        "source_kind": "section", "sources": [part], "text": TEXT[start:],
        "generation": {"podcast_script": script},
    }
    saved = client.post(f"/papers/{paper_id}/audio-records", json=body)
    assert saved.status_code == 201, saved.text
    assert saved.json()["source_kind"] == "section"
