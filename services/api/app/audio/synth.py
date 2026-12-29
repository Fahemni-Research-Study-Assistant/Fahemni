"""Speech generators the audio worker can call.

The worker only knows the `Synthesizer` shape below, so the real speech engine
(Piper/FFmpeg, #20) and podcast scripts (#17) plug in without changing it.

Until they exist, `FakeSynthesizer` returns short *silent* WAV audio with one
transcript segment per source slice. It proves the job pipeline (claim,
progress, retry, recovery, saving), not that speech works.

Choose the generator with AUDIO_SYNTHESIZER:
- unset or "fake": FakeSynthesizer
- "package.module:factory": any callable that returns a Synthesizer
"""

import importlib
import io
import os
import wave
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol


class SynthesisError(RuntimeError):
    """The input cannot be turned into audio; retrying the same input will not help."""


class SynthesisUnavailableError(SynthesisError):
    """The speech engine is down or busy; a later attempt may work."""


@dataclass
class AudioInput:
    """What the worker hands to a generator, read from the saved audio record."""

    kind: str  # "read_aloud" or "podcast"
    podcast_mode: str | None
    text: str
    sources: list[str]  # exact source slice texts, in order
    generation: dict = field(default_factory=dict)  # caller's voice/settings


@dataclass
class SpeechResult:
    """Audio plus the transcript the audio record stores.

    `segments` use Salma's completion format (app/audio_schemas.py):
    {"text", "source_positions", "start_ms", "end_ms"}. The transcript must be
    the segment texts joined with a newline.
    """

    audio: bytes
    media_type: str  # audio/wav, audio/mpeg or audio/ogg
    segments: list[dict]

    @property
    def transcript(self) -> str:
        return "\n".join(segment["text"] for segment in self.segments)


Progress = Callable[[int, int], None]  # (steps done, total steps)


class Synthesizer(Protocol):
    name: str
    timeout: float  # longest expected run, in seconds; sets the job lease

    def synthesize(self, request: AudioInput, progress: Progress) -> SpeechResult: ...


# Fake audio: 4 kHz, 8-bit mono silence (4 bytes per ms), 40 ms per word. The
# worst case, 100,000 one-letter words in the 200,000-character input limit, is
# about 16 MB, below the 25 MiB storage limit (tested).
_RATE = 4000
_MS_PER_WORD = 40
_SILENCE = b"\x80"  # the zero level of 8-bit PCM


def silent_wav(milliseconds: int) -> bytes:
    stream = io.BytesIO()
    with wave.open(stream, "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(1)
        output.setframerate(_RATE)
        output.writeframes(_SILENCE * max(1, _RATE * milliseconds // 1000))
    return stream.getvalue()


class FakeSynthesizer:
    """Silent stand-in for the speech engine.

    Reads every source slice as one segment, so the transcript equals the input,
    which read-aloud records require. For podcasts it also reads the input,
    because script writing (#17) is not part of this fake.

    `fail_first` raises SynthesisUnavailableError on the first N calls, to show
    automatic retry in tests and demos.
    """

    name = "fake-silent"
    timeout = 60.0

    def __init__(self, fail_first: int = 0):
        self.fail_first = fail_first
        self.calls = 0

    def synthesize(self, request: AudioInput, progress: Progress) -> SpeechResult:
        self.calls += 1
        if self.calls <= self.fail_first:
            raise SynthesisUnavailableError("Fake speech engine is unavailable (planned failure).")
        if request.kind == "podcast" and "podcast_script" in request.generation:
            from .podcast_plan import podcast_segments

            plan = podcast_segments(request)
        else:
            plan = [{"text": text, "source_positions": [position]}
                    for position, text in enumerate(request.sources)]
        segments, clock = [], 0
        for position, turn in enumerate(plan):
            text = turn["text"]
            duration = _MS_PER_WORD * max(1, len(text.split()))
            segment = {
                **turn,
                "start_ms": clock,
                "end_ms": clock + duration,
            }
            if request.kind == "podcast" and "evidence" not in segment:
                quote = text.strip()[:500].rstrip()
                if len(quote) < 8:
                    raise SynthesisError(
                        "Podcast source is too short for valid evidence."
                    )
                segment["evidence"] = [
                    {"source_position": position, "quote": quote}
                ]
            segments.append(segment)
            clock += duration
            progress(position + 1, len(plan))
        return SpeechResult(audio=silent_wav(clock), media_type="audio/wav", segments=segments)


def get_synthesizer() -> Synthesizer:
    """The generator named by AUDIO_SYNTHESIZER (default: the fake)."""
    choice = os.getenv("AUDIO_SYNTHESIZER", "fake").strip()
    if choice in ("", "fake"):
        # AUDIO_FAKE_FAIL_FIRST lets demos show automatic retry through the real queue.
        return FakeSynthesizer(fail_first=int(os.getenv("AUDIO_FAKE_FAIL_FIRST", "0")))
    module_name, _, attribute = choice.partition(":")
    if not module_name or not attribute:
        raise SynthesisError(
            f"AUDIO_SYNTHESIZER={choice!r} must be 'fake' or 'package.module:factory'."
        )
    try:
        factory = getattr(importlib.import_module(module_name), attribute)
    except (ImportError, AttributeError) as exc:
        raise SynthesisError(f"AUDIO_SYNTHESIZER={choice!r} could not be loaded.") from exc
    return factory()
