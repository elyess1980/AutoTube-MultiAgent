"""Title and description, built by code. The person approves them together with the video."""

import json
from pathlib import Path

from tools.definitions.text import plain
from tools.definitions.thumbnail_tool import make_thumbnail

DISCLOSURE = "This video uses an AI-generated voice, and its script was written with AI help."
MAX_DESCRIPTION_BYTES = 4900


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
    lines = [title, "", DISCLOSURE]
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
