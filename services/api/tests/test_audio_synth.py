"""Fake speech generator and generator selection (no database, Redis or speech engine)."""

import io
import wave

import pytest
from app.audio import synth
from app.audio.synth import AudioInput, FakeSynthesizer, SynthesisError, SynthesisUnavailableError
from app.audio_schemas import AudioComplete


def request(*sources):
    return AudioInput(kind="read_aloud", podcast_mode=None, text="\n".join(sources),
                      sources=list(sources))


def test_fake_reads_every_source_as_one_timed_segment():
    steps = []
    result = FakeSynthesizer().synthesize(
        request("First slice of text.", "Second slice here"), lambda d, t: steps.append((d, t)))

    assert result.transcript == "First slice of text.\nSecond slice here"
    assert [s["source_positions"] for s in result.segments] == [[0], [1]]
    assert result.segments[0]["start_ms"] == 0
    assert result.segments[0]["end_ms"] == result.segments[1]["start_ms"]
    assert steps == [(1, 2), (2, 2)]


def test_fake_audio_is_a_valid_silent_wav_of_the_transcript_length():
    result = FakeSynthesizer().synthesize(request("one two three four"), lambda d, t: None)
    with wave.open(io.BytesIO(result.audio)) as audio:
        frames = audio.readframes(audio.getnframes())
        duration_ms = 1000 * audio.getnframes() / audio.getframerate()
    assert result.media_type == "audio/wav"
    assert set(frames) == {0x80}  # silence
    assert duration_ms == result.segments[-1]["end_ms"]


def test_fake_output_matches_the_completion_contract():
    import uuid

    result = FakeSynthesizer().synthesize(request("A slice.", "Another one."), lambda d, t: None)
    AudioComplete(owner_token=uuid.uuid4(), expected_revision=1,
                  transcript=result.transcript, segments=result.segments)


def test_planned_failures_are_temporary():
    fake = FakeSynthesizer(fail_first=1)
    with pytest.raises(SynthesisUnavailableError):
        fake.synthesize(request("text"), lambda d, t: None)
    assert fake.synthesize(request("text"), lambda d, t: None).transcript == "text"


def test_longest_input_stays_under_the_storage_limit():
    from app.services.audio_store import MAX_AUDIO_BYTES

    words = " ".join(["w"] * 100_000)  # 200,000 characters, the input limit
    result = FakeSynthesizer().synthesize(request(words[:199_999]), lambda d, t: None)
    assert len(result.audio) < MAX_AUDIO_BYTES


def test_generator_is_chosen_by_environment(monkeypatch):
    monkeypatch.delenv("AUDIO_SYNTHESIZER", raising=False)
    assert isinstance(synth.get_synthesizer(), FakeSynthesizer)

    monkeypatch.setenv("AUDIO_SYNTHESIZER", "app.audio.synth:FakeSynthesizer")
    assert isinstance(synth.get_synthesizer(), FakeSynthesizer)

    for bad in ("not-a-path", "app.audio.synth:Missing", "no.such.module:factory"):
        monkeypatch.setenv("AUDIO_SYNTHESIZER", bad)
        with pytest.raises(SynthesisError):
            synth.get_synthesizer()
