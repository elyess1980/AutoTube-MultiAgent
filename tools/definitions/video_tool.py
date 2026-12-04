"""FFmpeg: one encoded segment per section, then a join without re-encoding."""

import subprocess
from pathlib import Path

from tools.definitions.http import ToolError


def run_ffmpeg(args: list[str], cwd: Path) -> None:
    command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args]
    result = subprocess.run(command, cwd=cwd, capture_output=True, text=True, errors="replace",
                            check=False)
    if result.returncode != 0:
        raise ToolError("ffmpeg failed: " + result.stderr.strip()[-600:])


def render_segment(folder: Path, pictures: list[str], durations: list[float], wav: str, ass: str,
                   out: str, size: tuple[int, int] = (1920, 1080)) -> None:
    """Show each slide for the length of its caption, burn the captions, add the voice."""
    listing = Path(out).with_suffix(".txt").name
    lines = [f"file '{p}'\nduration {d:.3f}\n" for p, d in zip(pictures, durations, strict=True)]
    lines.append(f"file '{pictures[-1]}'\n")  # the concat demuxer needs the last one twice
    (folder / listing).write_text("".join(lines), encoding="utf-8")
    seconds = sum(durations)
    chain = f"fps=24,scale={size[0]}:{size[1]},format=yuv420p,subtitles={ass}"
    partial = Path(out).with_suffix(".part.mp4").name
    run_ffmpeg(["-f", "concat", "-safe", "0", "-i", listing, "-i", wav, "-vf", chain,
                "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage", "-crf", "23",
                "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2",
                "-t", f"{seconds:.3f}", partial], folder)
    (folder / partial).replace(folder / out)


def join_segments(folder: Path, segments: list[str], out: str) -> None:
    listing = folder / "segments.txt"
    listing.write_text("".join(f"file '{name}'\n" for name in segments), encoding="utf-8")
    partial = Path(out).with_suffix(".part.mp4").name
    run_ffmpeg(["-f", "concat", "-safe", "0", "-i", listing.name, "-c", "copy",
                "-movflags", "+faststart", partial], folder)
    (folder / partial).replace(folder / out)
