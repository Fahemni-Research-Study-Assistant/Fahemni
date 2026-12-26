
"""Unit tests for the Piper/FFmpeg speech adapter.

No voice model, real inference, or FFmpeg installation required.
"""

import subprocess
from pathlib import Path

import pytest

from app.audio.synth import (
    AudioInput,
    SynthesisError,
    SynthesisUnavailableError,
)

from app.audio.piper_synth import (
    PiperSynthesizer,
    create_synthesizer,
)


def make_request(sources, kind="read_aloud"):
    return AudioInput(
        kind=kind,
        podcast_mode=None,
        text="\n".join(sources),
        sources=sources,
    )


class MockVoice:
    """Deterministic WAV generator for unit testing."""

    def __init__(self):
        self.received_text = []

    def synthesize_wav(self, text, output):
        self.received_text.append(text)

        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(16000)

        # Exactly one second of PCM audio.
        output.writeframes(b"\x00\x00" * 16000)


@pytest.fixture
def mock_engine(monkeypatch):
    engine = PiperSynthesizer("/unused/model.onnx")
    voice = MockVoice()

    monkeypatch.setattr(
        engine, "_load_voice", lambda: voice
    )

    monkeypatch.setattr(
        "app.audio.piper_synth.shutil.which",
        lambda name: "/mock/ffmpeg",
    )

    def mock_encode(command, **kwargs):
        Path(command[-1]).write_bytes(b"mock-mp3")
        return subprocess.CompletedProcess(
            command, 0
        )

    monkeypatch.setattr(
        "app.audio.piper_synth.subprocess.run",
        mock_encode,
    )

    return engine, voice


def test_returns_audio(mock_engine):
    engine, _ = mock_engine

    result = engine.synthesize(
        make_request(["Research text."]),
        lambda done, total: None,
    )

    assert result.audio == b"mock-mp3"
    assert result.media_type == "audio/mpeg"


def test_preserves_exact_transcript(mock_engine):
    engine, _ = mock_engine

    sources = [
        "Neural networks learn.",
        "Gradient descent\n minimizes loss.",
    ]

    result = engine.synthesize(
        make_request(sources),
        lambda done, total: None,
    )

    assert result.transcript == "\n".join(sources)


def test_normalizes_only_speech_input(mock_engine):
    engine, voice = mock_engine

    original = "Gradient descent\n  minimizes loss."

    result = engine.synthesize(
        make_request([original]),
        lambda done, total: None,
    )

    assert voice.received_text == [
        "Gradient descent minimizes loss."
    ]

    assert result.segments[0]["text"] == original


def test_source_positions(mock_engine):
    engine, _ = mock_engine

    result = engine.synthesize(
        make_request(["First.", "Second.", "Third."]),
        lambda done, total: None,
    )

    assert [
        segment["source_positions"]
        for segment in result.segments
    ] == [[0], [1], [2]]


def test_continuous_timestamps(mock_engine):
    engine, _ = mock_engine

    result = engine.synthesize(
        make_request(["First.", "Second."]),
        lambda done, total: None,
    )

    assert result.segments[0]["start_ms"] == 0
    assert result.segments[0]["end_ms"] == 1000

    assert result.segments[1]["start_ms"] == 1000
    assert result.segments[1]["end_ms"] == 2000


def test_progress_reporting(mock_engine):
    engine, _ = mock_engine
    updates = []

    engine.synthesize(
        make_request(["First.", "Second."]),
        lambda done, total: updates.append(
            (done, total)
        ),
    )

    assert updates == [
        (0, 2),
        (1, 2),
        (2, 2),
    ]


@pytest.mark.parametrize(
    "sources,kind,message",
    [
        ([], "read_aloud", "No audio source"),
        (["   "], "read_aloud", "must contain text"),
        (["Text"], "podcast", "read-aloud only"),
    ],
)
def test_invalid_requests(sources, kind, message):
    engine = create_synthesizer()

    with pytest.raises(SynthesisError, match=message):
        engine.synthesize(
            make_request(sources, kind),
            lambda done, total: None,
        )


def test_transcript_mismatch():
    engine = create_synthesizer()

    request = AudioInput(
        kind="read_aloud",
        podcast_mode=None,
        text="Original text",
        sources=["Different text"],
    )

    with pytest.raises(
        SynthesisError, match="does not match"
    ):
        engine.synthesize(
            request,
            lambda done, total: None,
        )


def test_missing_ffmpeg(monkeypatch):
    engine = create_synthesizer()

    monkeypatch.setattr(
        "app.audio.piper_synth.shutil.which",
        lambda name: None,
    )

    with pytest.raises(
        SynthesisError, match="FFmpeg is not installed"
    ):
        engine.synthesize(
            make_request(["Test"]),
            lambda done, total: None,
        )


def test_missing_model(monkeypatch, tmp_path):
    engine = PiperSynthesizer(
        str(tmp_path / "missing.onnx")
    )

    monkeypatch.setattr(
        "app.audio.piper_synth.shutil.which",
        lambda name: "/mock/ffmpeg",
    )

    with pytest.raises(
        SynthesisError, match="model is missing"
    ):
        engine.synthesize(
            make_request(["Test"]),
            lambda done, total: None,
        )


def test_encoding_timeout(mock_engine, monkeypatch):
    engine, _ = mock_engine

    def fail_encode(*args, **kwargs):
        raise subprocess.TimeoutExpired(
            cmd="ffmpeg", timeout=120
        )

    monkeypatch.setattr(
        "app.audio.piper_synth.subprocess.run",
        fail_encode,
    )

    with pytest.raises(SynthesisUnavailableError):
        engine.synthesize(
            make_request(["Test"]),
            lambda done, total: None,
        )


def test_encoding_failure(mock_engine, monkeypatch):
    engine, _ = mock_engine

    def fail_encode(*args, **kwargs):
        raise subprocess.CalledProcessError(
            returncode=1, cmd="ffmpeg"
        )

    monkeypatch.setattr(
        "app.audio.piper_synth.subprocess.run",
        fail_encode,
    )

    with pytest.raises(
        SynthesisError, match="could not encode"
    ):
        engine.synthesize(
            make_request(["Test"]),
            lambda done, total: None,
        )


def test_audio_storage_limit(mock_engine, monkeypatch):
    engine, _ = mock_engine

    monkeypatch.setattr(
        "app.audio.piper_synth.MAX_AUDIO_BYTES",
        4,
    )

    with pytest.raises(
        SynthesisError, match="storage limit"
    ):
        engine.synthesize(
            make_request(["Test"]),
            lambda done, total: None,
        )


def test_factory_model_configuration(monkeypatch):
    monkeypatch.setenv(
        "PIPER_MODEL_PATH", "/custom/voice.onnx"
    )

    engine = create_synthesizer()

    assert engine.model_path == Path(
        "/custom/voice.onnx"
    )
