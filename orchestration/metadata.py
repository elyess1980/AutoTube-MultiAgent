"""Title and description, built by code. The person approves them together with the video."""

import itertools
import json
from pathlib import Path

from tools.definitions.text import plain
from tools.definitions.thumbnail_tool import make_thumbnail

DISCLOSURE = "This video uses an AI-generated voice, and its script was written with AI help."
VALUE = "Every diagram is drawn by this program from the sources listed below."
MAX_DESCRIPTION_BYTES = 4900
MIN_CHAPTER_SECONDS = 10  # YouTube ignores chapters that are shorter


def _clock(seconds: float) -> str:
    return f"{int(seconds) // 60:02d}:{int(seconds) % 60:02d}"


def chapters(folder: Path, sections: list[dict]) -> list[str]:
    """Start time of each section, from the durations the render really wrote."""
    starts, offset = [], 0.0
    for number, section in enumerate(sections, 1):
        records = sorted((folder / "work").glob(f"seg_{number}_*.json"))
        if not records:  # no video rendered yet: no guess, no chapters
            return []
        timings = json.loads(records[0].read_text(encoding="utf-8"))["timings"]
        starts.append((offset, section["heading"]))
        offset += timings[-1][1]
    if len(starts) < 3:  # YouTube needs at least three chapters
        return []
    if any(b[0] - a[0] < MIN_CHAPTER_SECONDS for a, b in itertools.pairwise(starts)):
        return []
    return ["", "Chapters:"] + [f"{_clock(start)} {_safe(heading)}" for start, heading in starts]


def _safe(text: str) -> str:
    return plain(text).replace("<", "(").replace(">", ")")


def build_metadata(folder: Path) -> dict:
    """Write thumbnail.png, and metadata.json from the script and the facts it actually cites."""
    script = json.loads((folder / "script.json").read_text(encoding="utf-8"))
    facts_file = folder / "facts.json"
    facts = json.loads(facts_file.read_text(encoding="utf-8")) if facts_file.exists() else []
    urls = {f["id"]: f["url"] for f in facts}
    sources = sorted({urls[i] for s in script["sections"] for c in s.get("claims", [])
                      for i in c["fact_ids"] if i in urls})
    title = _safe(" ".join(script["title"].split()))
    if len(title) > 100:
        title = title[:100].rsplit(" ", 1)[0]
    lines = [title, "", DISCLOSURE, VALUE]
    lines += chapters(folder, script["sections"])
    if sources:
        lines += ["", "Sources:"]
        for url in sources:
            if len("\n".join([*lines, url]).encode()) > MAX_DESCRIPTION_BYTES:
                break
            lines.append(_safe(url))
    make_thumbnail(folder / "thumbnail.png", title, len(title))
    metadata = {"title": title, "description": "\n".join(lines)}
    (folder / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return metadata
