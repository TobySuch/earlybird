"""Tests for app/tts/audio.py."""

import shutil
import subprocess
from unittest.mock import patch

import pytest
from mutagen.mp3 import MP3

from app.tts.audio import synthesize_to_file

LONG_TEXT = "\n\n".join(["a" * 3000, "b" * 3000, "c" * 3000])

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def test_short_text_does_not_need_ffmpeg(tmp_path):
    output = tmp_path / "out.mp3"
    with patch("app.tts.audio.shutil.which", return_value=None):
        synthesize_to_file("Hello", lambda chunk: [b"au", b"dio"], output)
    assert output.read_bytes() == b"audio"


def test_missing_ffmpeg_fails_before_synthesis(tmp_path):
    calls = []
    with patch("app.tts.audio.shutil.which", return_value=None):
        with pytest.raises(RuntimeError, match="ffmpeg is required"):
            synthesize_to_file(LONG_TEXT, calls.append, tmp_path / "out.mp3")
    assert calls == []


@needs_ffmpeg
def test_long_text_is_joined_into_one_mp3(tmp_path):
    tone = tmp_path / "tone.mp3"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=1", str(tone)], check=True
    )
    audio = tone.read_bytes()
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    chunks = []

    def synthesize(chunk):
        chunks.append(chunk)
        return [audio]

    synthesize_to_file(LONG_TEXT, synthesize, out_dir / "episode.mp3")

    assert chunks == LONG_TEXT.split("\n\n")
    # The header must describe the whole file, not just the first chunk.
    assert MP3(out_dir / "episode.mp3").info.length == pytest.approx(3, abs=0.3)
    assert [p.name for p in out_dir.iterdir()] == ["episode.mp3"]


@needs_ffmpeg
def test_ffmpeg_failure_raises_and_leaves_no_file(tmp_path):
    with pytest.raises(RuntimeError, match="ffmpeg failed"):
        synthesize_to_file(LONG_TEXT, lambda chunk: [b"not audio"], tmp_path / "out.mp3")
    assert list(tmp_path.iterdir()) == []
