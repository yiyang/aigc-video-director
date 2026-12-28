"""SRT, alignment and silent TTS tests."""

from avd.audio.align import check_alignment, parse_word_cues
from avd.audio.srt import parse_srt, render_srt, timestamp_srt
from avd.audio.tts import SilentTTSBackend
from avd.config.models import AudioConfig
from avd.domain.scene import NarrationLine


def test_srt_roundtrip():
    lines = [
        NarrationLine(id="n1", text="第一句", start_ms=0, end_ms=1500),
        NarrationLine(id="n2", text="第二句", start_ms=1600, end_ms=3200),
    ]
    raw = render_srt(lines)
    assert timestamp_srt(1500) == "00:00:01,500"
    parsed = parse_srt(raw)
    assert parsed == [(0, 1500, "第一句"), (1600, 3200, "第二句")]


def test_alignment_pass_and_fail():
    lines = [NarrationLine(id="n1", text="量子力学", start_ms=0, end_ms=1000)]
    cues = parse_word_cues(
        {"words": [
            {"text": "量", "start_ms": 0, "end_ms": 240, "line_id": "n1"},
            {"text": "子", "start_ms": 240, "end_ms": 480, "line_id": "n1"},
            {"text": "力", "start_ms": 480, "end_ms": 740, "line_id": "n1"},
            {"text": "学", "start_ms": 740, "end_ms": 980, "line_id": "n1"},
        ]}
    )
    report = check_alignment(lines, cues)
    assert report.ok and report.cue_count == 4
    bad = parse_word_cues({"words": [{"text": "错", "start_ms": 0, "end_ms": 300}]})
    assert not check_alignment(lines, bad).ok


def test_silent_backend_writes_exact_wav(tmp_path):
    lines = [NarrationLine(id="n1", text="测试", start_ms=0, end_ms=1000)]
    segs = SilentTTSBackend().synthesize(lines, tmp_path, AudioConfig(sample_rate=8000))
    assert len(segs) == 1 and segs[0].audio_path.exists()
    assert segs[0].audio_path.stat().st_size > 8000 * 2
