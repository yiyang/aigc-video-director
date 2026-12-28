"""TTS backends, forced alignment and subtitle generation."""

from avd.audio.align import AlignmentReport, check_alignment, parse_word_cues
from avd.audio.srt import parse_srt, render_srt, timestamp_srt
from avd.audio.tts import AudioSegment, SilentTTSBackend, TTSSegment, synthesize

__all__ = [
    "AlignmentReport",
    "AudioSegment",
    "SilentTTSBackend",
    "TTSSegment",
    "check_alignment",
    "parse_srt",
    "parse_word_cues",
    "render_srt",
    "synthesize",
    "timestamp_srt",
]
