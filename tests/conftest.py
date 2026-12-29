"""Shared test fixtures and capability gates.

Some tests shell out to ffmpeg/ffprobe. pyproject.toml declares an
`integration` marker for exactly that case, but the suites that need the
binaries do not all carry it, so on a host without ffmpeg they hard-fail
instead of skipping. Centralising the check here keeps that knowledge in one
place.

Usage: mark a test or module with `@pytest.mark.requires_ffmpeg`.
"""

from __future__ import annotations

import shutil

import pytest

HAS_FFMPEG = shutil.which("ffmpeg") is not None
HAS_FFPROBE = shutil.which("ffprobe") is not None


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "requires_ffmpeg: needs the ffmpeg and ffprobe binaries on PATH",
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if HAS_FFMPEG and HAS_FFPROBE:
        return
    skip = pytest.mark.skip(reason="ffmpeg/ffprobe not installed")
    for item in items:
        if "requires_ffmpeg" in item.keywords:
            item.add_marker(skip)
