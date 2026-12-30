"""Turn a script of any length into one MP3 file."""

from __future__ import annotations

import logging
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Iterable
from pathlib import Path

from app.tts.chunking import split_text

logger = logging.getLogger(__name__)


def _write(path: Path, data: Iterable[bytes]) -> None:
    with open(path, "wb") as f:
        for block in data:
            f.write(block)


def synthesize_to_file(
    text: str, synthesize: Callable[[str], Iterable[bytes]], output_path: Path
) -> None:
    """Call `synthesize` once per chunk of `text` and save the joined MP3.

    ffmpeg is only needed when the text takes more than one request.
    """
    chunks = split_text(text)
    if len(chunks) == 1:
        _write(output_path, synthesize(chunks[0]))
        return

    # Fail before paying for audio that could not be joined.
    if shutil.which("ffmpeg") is None:
        raise RuntimeError("ffmpeg is required to generate audio for long episodes")

    logger.info("Generating audio in %d chunks", len(chunks))
    with tempfile.TemporaryDirectory(dir=output_path.parent) as tmp:
        tmp_dir = Path(tmp)
        names = [f"part_{i}.mp3" for i in range(len(chunks))]
        for name, chunk in zip(names, chunks, strict=True):
            _write(tmp_dir / name, synthesize(chunk))

        list_path = tmp_dir / "parts.txt"
        list_path.write_text("".join(f"file '{name}'\n" for name in names))
        joined = tmp_dir / "joined.mp3"
        # Stream copy: no re-encoding, and ffmpeg writes a header with the full duration.
        result = subprocess.run(
            ["ffmpeg", "-v", "error", "-f", "concat", "-i", str(list_path), "-c", "copy"]
            + [str(joined)],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise RuntimeError(f"ffmpeg failed to join audio: {result.stderr.strip()}")
        joined.replace(output_path)
