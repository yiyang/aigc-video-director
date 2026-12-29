"""Tests for the real-voice synthesis pipeline."""

from __future__ import annotations

from pathlib import Path

import pytest

from avd.audio.synthesis import (
    block_cache_key,
    group_blocks,
    synthesize_narration,
)
from avd.config.models import AudioConfig
from avd.domain.scene import NarrationLine


def _lines(texts: list[str]) -> list[NarrationLine]:
    out: list[NarrationLine] = []
    cursor = 0
    for idx, text in enumerate(texts):
        out.append(
            NarrationLine(
                id=f"n{idx}",
                text=text,
                start_ms=cursor,
                end_ms=cursor + 1000,
            )
        )
        cursor += 1200
    return out


def test_group_blocks_respects_char_budget() -> None:
    lines = _lines(["短句一。", "短句二。", "短句三。"])
    blocks = group_blocks(lines, unit="block", block_chars=10)
    assert len(blocks) >= 2
    assert all(b.text for b in blocks)
    # Every line must land in exactly one block.
    ids = [lid for b in blocks for lid in b.line_ids]
    assert sorted(ids) == sorted(ln.id for ln in lines)


def test_group_blocks_sentence_unit_keeps_one_line_each() -> None:
    lines = _lines(["一。", "二。", "三。"])
    blocks = group_blocks(lines, unit="sentence")
    assert len(blocks) == 3
    assert all(len(b.line_ids) == 1 for b in blocks)


def test_group_blocks_act_unit_is_single_block() -> None:
    lines = _lines(["一。", "二。", "三。"])
    blocks = group_blocks(lines, unit="act")
    assert len(blocks) == 1
    assert len(blocks[0].line_ids) == 3


def test_block_cache_key_changes_with_voice_and_speed() -> None:
    a = block_cache_key("文本", "zh-CN-XiaoxiaoNeural", 1.0)
    b = block_cache_key("文本", "zh-CN-YunxiNeural", 1.0)
    c = block_cache_key("文本", "zh-CN-XiaoxiaoNeural", 1.1)
    assert a != b
    assert a != c
    assert a == block_cache_key("文本", "zh-CN-XiaoxiaoNeural", 1.0)


@pytest.mark.requires_ffmpeg
def test_silent_backend_produces_master_and_timings(tmp_path: Path) -> None:
    cfg = AudioConfig(tts_backend="silent", tts_unit="sentence", sample_rate=16000)
    lines = _lines(["第一句话。", "第二句话。"])
    result = synthesize_narration(lines, tmp_path / "audio", cfg, gap_ms=100)

    assert result.master_path is not None
    assert result.master_path.exists()
    assert result.master_path.stat().st_size > 44
    assert result.total_ms > 0
    # Every narration line must receive a measured timing.
    assert set(result.line_timings) == {"n0", "n1"}
    for start, end in result.line_timings.values():
        assert end > start


@pytest.mark.requires_ffmpeg
def test_synthesized_timings_are_monotonic_and_non_overlapping(tmp_path: Path) -> None:
    cfg = AudioConfig(tts_backend="silent", tts_unit="sentence", sample_rate=16000)
    lines = _lines(["第一句话。", "第二句话。", "第三句话。"])
    result = synthesize_narration(lines, tmp_path / "audio", cfg, gap_ms=100)

    ordered = [result.line_timings[ln.id] for ln in lines]
    for prev, nxt in zip(ordered, ordered[1:], strict=False):
        assert prev[1] <= nxt[0]


@pytest.mark.requires_ffmpeg
def test_second_run_reuses_cached_blocks(tmp_path: Path) -> None:
    cfg = AudioConfig(tts_backend="silent", tts_unit="sentence", sample_rate=16000)
    lines = _lines(["第一句话。", "第二句话。"])
    first = synthesize_narration(lines, tmp_path / "audio", cfg)
    assert first.synthesized_blocks == 2
    assert first.reused_blocks == 0

    second = synthesize_narration(lines, tmp_path / "audio", cfg)
    assert second.synthesized_blocks == 0
    assert second.reused_blocks == 2
    # Timings must be stable across a cache hit.
    assert second.line_timings == first.line_timings


@pytest.mark.requires_ffmpeg
def test_cache_key_includes_voice_so_voice_change_invalidates(tmp_path: Path) -> None:
    lines = _lines(["只有一句。"])
    cfg_a = AudioConfig(tts_backend="silent", tts_unit="sentence", voice="zh-CN-XiaoxiaoNeural")
    cfg_b = AudioConfig(tts_backend="silent", tts_unit="sentence", voice="zh-CN-YunxiNeural")
    synthesize_narration(lines, tmp_path / "audio", cfg_a)
    result = synthesize_narration(lines, tmp_path / "audio", cfg_b)
    assert result.synthesized_blocks == 1
    assert result.reused_blocks == 0


@pytest.mark.requires_ffmpeg
def test_master_wav_duration_matches_reported_total(tmp_path: Path) -> None:
    import wave

    cfg = AudioConfig(tts_backend="silent", tts_unit="sentence", sample_rate=16000, channels=1)
    lines = _lines(["第一句话。", "第二句话。"])
    result = synthesize_narration(lines, tmp_path / "audio", cfg, gap_ms=150)
    assert result.master_path is not None

    with wave.open(str(result.master_path), "rb") as wf:
        frames = wf.getnframes()
        rate = wf.getframerate()
    measured_ms = round(frames * 1000 / rate)
    assert abs(measured_ms - result.total_ms) <= 2


def test_empty_narration_returns_empty_result(tmp_path: Path) -> None:
    cfg = AudioConfig(tts_backend="silent")
    result = synthesize_narration([], tmp_path / "audio", cfg)
    assert result.blocks == []
    assert result.master_path is None
