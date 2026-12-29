"""Validated saved podcast scripts, shared by real and test speech engines."""

from app.audio_podcast import PodcastScriptResponse
from app.concepts.grounding import locate_quote

from .synth import SynthesisError


def script_response(generation):
    return PodcastScriptResponse.model_validate(generation["podcast_script"])


def podcast_speakers(request):
    """The speaker role of each turn, in the order of `podcast_segments`."""
    return [segment.speaker_role for segment in script_response(request.generation).segments]


def podcast_segments(request, announce_speakers=True):
    """Return the actual spoken turns, citing the immutable source slices.

    `announce_speakers` says "Host A." before each turn, for an engine with a single voice.
    """
    if request.kind != "podcast" or "podcast_script" not in request.generation:
        raise SynthesisError("A saved podcast script is required for podcast speech.")
    script = script_response(request.generation)
    if script.mode != request.podcast_mode or len(script.sources) != len(request.sources):
        raise SynthesisError("Podcast script and saved audio input do not match.")
    roles = {
        "two_host": {"host_a": "Host A", "host_b": "Host B"},
        "interview": {"host": "Host", "guest": "Guest"},
        "lecture": {"narrator": "Narrator"},
    }[script.mode]
    if {segment.speaker_role for segment in script.segments} != set(roles):
        raise SynthesisError("Podcast speakers do not match the selected mode.")
    result = []
    for segment in script.segments:
        positions = sorted(set(segment.source_positions))
        evidence = []
        for item in segment.evidence:
            position = item.source_position
            if position not in positions or position >= len(request.sources):
                raise SynthesisError("Podcast evidence references an unknown source.")
            ref = script.sources[position]
            if (item.passage_id, item.page_number, item.source_id) != (
                ref.passage_id,
                ref.page_number,
                ref.source_id,
            ):
                raise SynthesisError("Podcast evidence references a different passage.")
            candidate = {
                "passage_id": ref.passage_id,
                "page_number": ref.page_number,
                "text": request.sources[position],
            }
            found = locate_quote(item.quote, [candidate], preferred=candidate)
            if found is None or found[1] != item.quote:
                raise SynthesisError("Podcast evidence is absent from the saved source.")
            evidence.append({"source_position": position, "quote": item.quote})
        if set(positions) != {item["source_position"] for item in evidence}:
            raise SynthesisError("Every podcast source position must have evidence.")
        # One configured voice announces the roles; two voices do not need to.
        # Preserve exactly what will actually be spoken.
        text = segment.text
        if announce_speakers and script.mode != "lecture":
            text = f"{roles[segment.speaker_role]}. {text}"
        result.append({"text": text, "source_positions": positions, "evidence": evidence})
    return result
