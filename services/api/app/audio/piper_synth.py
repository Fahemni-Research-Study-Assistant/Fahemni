
"""Local Piper speech synthesis and FFmpeg encoding for Fahemni."""

import io
import os
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

from .podcast_plan import podcast_segments, podcast_speakers
from .synth import (
    AudioInput,
    Progress,
    SpeechResult,
    SynthesisError,
    SynthesisUnavailableError,
)

MAX_AUDIO_BYTES = 25 * 1024 * 1024
MP3_BITRATE = "64k"
# A short breath between podcast turns, so the speakers do not talk over each other.
TURN_PAUSE_SECONDS = 0.4
# These roles use the second voice; every other role uses the first.
SECOND_VOICE_ROLES = {"host_b", "guest"}


class PiperSynthesizer:
    """Generate read-aloud or saved podcast speech with source-linked transcripts."""

    name = "piper-ffmpeg-cpu"
    timeout = 1800.0

    def __init__(self, model_path: str, second_model_path: str | None = None):
        self.model_path = Path(model_path)
        self.voice = None
        # Optional second voice for podcasts with two speakers.
        self.second = PiperSynthesizer(second_model_path) if second_model_path else None

    def _load_voice(self):
        if self.voice is not None:
            return self.voice

        if not self.model_path.is_file():
            raise SynthesisError("Piper voice model is missing.")

        config_path = Path(f"{self.model_path}.json")
        if not config_path.is_file():
            raise SynthesisError("Piper voice configuration is missing.")

        try:
            from piper_tts import PiperVoice
        except ImportError as exc:
            raise SynthesisError(
                "Piper is not installed in the audio worker."
            ) from exc

        try:
            self.voice = PiperVoice.load(str(self.model_path))
        except Exception as exc:
            raise SynthesisError(
                "Piper voice model could not be loaded."
            ) from exc

        return self.voice

    def synthesize(
        self,
        request: AudioInput,
        progress: Progress,
    ) -> SpeechResult:

        if request.kind not in ("read_aloud", "podcast"):
            raise SynthesisError("Unsupported audio kind.")
        if request.kind == "podcast" and "podcast_script" not in request.generation:
            raise SynthesisError("Piper requires a saved podcast script; legacy inputs are read-aloud only.")

        if not request.sources:
            raise SynthesisError("No audio source text provided.")

        if any(
            not isinstance(text, str) or not text.strip()
            for text in request.sources
        ):
            raise SynthesisError("Audio sources must contain text.")

        if "\n".join(request.sources) != request.text:
            raise SynthesisError(
                "Source text does not match the original transcript."
            )

        plan = (
            podcast_segments(request, announce_speakers=self.second is None)
            if request.kind == "podcast" else
            [{"text": text, "source_positions": [position]}
             for position, text in enumerate(request.sources)]
        )
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg is None:
            raise SynthesisError("FFmpeg is not installed.")

        voices = [self._load_voice()] * len(plan)
        if request.kind == "podcast" and self.second is not None:
            roles = podcast_speakers(request)
            if SECOND_VOICE_ROLES.intersection(roles):
                second = self.second._load_voice()
                voices = [
                    second if role in SECOND_VOICE_ROLES else first
                    for role, first in zip(roles, voices)
                ]

        segments = []
        total_frames = 0
        audio_format = None
        total_sources = len(plan)

        progress(0, total_sources)

        with tempfile.TemporaryDirectory(
            prefix="fahemni-audio-"
        ) as directory:

            wav_path = Path(directory) / "combined.wav"
            mp3_path = Path(directory) / "output.mp3"

            with wave.open(str(wav_path), "wb") as combined:

                for position, turn in enumerate(plan):
                    original_text = turn["text"]
                    # Normalize only speech input.
                    # Never alter the stored transcript.
                    speech_text = " ".join(original_text.split())

                    buffer = io.BytesIO()

                    try:
                        with wave.open(buffer, "wb") as output:
                            voices[position].synthesize_wav(
                                speech_text, output
                            )
                    except MemoryError as exc:
                        raise SynthesisUnavailableError(
                            "Insufficient memory for speech synthesis."
                        ) from exc
                    except Exception as exc:
                        raise SynthesisError(
                            "Piper failed to synthesize source text."
                        ) from exc

                    buffer.seek(0)

                    with wave.open(buffer, "rb") as source:
                        current_format = (
                            source.getnchannels(),
                            source.getsampwidth(),
                            source.getframerate(),
                        )

                        if audio_format is None:
                            audio_format = current_format

                            combined.setnchannels(
                                source.getnchannels()
                            )
                            combined.setsampwidth(
                                source.getsampwidth()
                            )
                            combined.setframerate(
                                source.getframerate()
                            )

                        elif current_format != audio_format:
                            raise SynthesisError(
                                "Inconsistent WAV audio formats. "
                                "Both podcast voices need the same sample rate."
                            )

                        frame_count = source.getnframes()
                        rate = source.getframerate()

                        if frame_count <= 0:
                            raise SynthesisError(
                                "Piper generated empty audio."
                            )

                        start_ms = round(
                            total_frames * 1000 / rate
                        )

                        # The pause belongs to the turn before it, so timings stay continuous.
                        pause = (
                            round(rate * TURN_PAUSE_SECONDS)
                            if request.kind == "podcast" and position + 1 < len(plan)
                            else 0
                        )
                        total_frames += frame_count + pause

                        end_ms = round(
                            total_frames * 1000 / rate
                        )

                        # Reject oversized estimated MP3 recordings.
                        estimated_bytes = total_frames / rate * 8000

                        if estimated_bytes > MAX_AUDIO_BYTES:
                            raise SynthesisError(
                                "Generated audio exceeds the storage limit."
                            )

                        if end_ms <= start_ms:
                            raise SynthesisError(
                                "Generated audio duration is invalid."
                            )

                        combined.writeframes(
                            source.readframes(frame_count)
                            + bytes(pause * source.getsampwidth() * source.getnchannels())
                        )

                    segments.append({
                        **turn,
                        "start_ms": start_ms,
                        "end_ms": end_ms,
                    })

                    progress(position + 1, total_sources)

            try:
                subprocess.run(
                    [
                        ffmpeg,
                        "-hide_banner",
                        "-loglevel", "error",
                        "-nostdin",
                        "-y",
                        "-i", str(wav_path),
                        "-codec:a", "libmp3lame",
                        "-b:a", MP3_BITRATE,
                        str(mp3_path),
                    ],
                    check=True,
                    capture_output=True,
                    timeout=120,
                )
            except subprocess.TimeoutExpired as exc:
                raise SynthesisUnavailableError(
                    "FFmpeg encoding timed out."
                ) from exc
            except subprocess.CalledProcessError as exc:
                raise SynthesisError(
                    "FFmpeg could not encode the audio."
                ) from exc

            if not mp3_path.is_file():
                raise SynthesisError("MP3 output was not created.")

            size = mp3_path.stat().st_size

            if size == 0:
                raise SynthesisError("Generated MP3 is empty.")

            if size > MAX_AUDIO_BYTES:
                raise SynthesisError(
                    "MP3 exceeds the 25 MiB storage limit."
                )

            return SpeechResult(
                audio=mp3_path.read_bytes(),
                media_type="audio/mpeg",
                segments=segments,
            )


def create_synthesizer() -> PiperSynthesizer:
    """Factory used by the existing audio worker."""

    model_path = os.getenv(
        "PIPER_MODEL_PATH",
        "/audio/voices/en_US-lessac-medium.onnx",
    )

    # Without a second voice, podcasts still work: one voice announces each speaker.
    return PiperSynthesizer(model_path, os.getenv("PIPER_SECOND_MODEL_PATH") or None)
