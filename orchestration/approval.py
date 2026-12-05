"""Human gate. Only a person typing in a terminal can approve, and only the file they were shown.

Code only: no model and no agent can reach this. There is no timeout and no automatic approval.
"""

import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from database import db
from orchestration.metadata import build_metadata
from orchestration.state import VideoStatus as S

CHECKLIST = """
Before you decide, check:
  [ ] You watched the whole video with sound.
  [ ] The facts match the sources listed in script.md.
  [ ] No copied, harmful or misleading content, and the title is honest.
  [ ] The thumbnail is readable and matches the video.
Type APPROVE or REJECT in capital letters. Anything else: no decision.
APPROVE uploads the video to YouTube right away, as PRIVATE.
"""


def open_file(path: Path) -> None:
    """Never fail here: a missing viewer must not stop a review."""
    try:
        if os.name == "nt":
            os.startfile(path)  # default application
        else:
            subprocess.run(["xdg-open", str(path)], check=False)
        return
    except OSError:
        pass
    if os.name == "nt" and path.suffix == ".png":
        try:
            subprocess.Popen(["mspaint", str(path)])  # no picture app set: use Paint
            return
        except OSError:
            pass
    print(f"Could not open it automatically. Open this file yourself: {path}")


def review(conn, video_id: int, folder: Path, ask=input, show=open_file,
           interactive=None) -> S | None:
    """Return the new status, or None when the person decided nothing."""
    status = db.get_status(conn, video_id)
    if status not in (S.RENDERED, S.APPROVED):
        raise ValueError(f"nothing to review (status: {status})")
    if not (sys.stdin.isatty() if interactive is None else interactive):
        raise ValueError("approval needs a person at the terminal")
    video = folder / "video.mp4"
    if not video.exists():
        raise ValueError(f"video file missing: {video}")
    metadata = build_metadata(folder)
    files = (video, folder / "metadata.json", folder / "thumbnail.png")
    shown = [db.file_sha256(f) for f in files]
    print(f"Video : {video}\nScript: {folder / 'script.md'}")
    print(f"\nTITLE: {metadata['title']}\n\nDESCRIPTION:\n{metadata['description']}")
    for warning in json.loads((folder / "script.json").read_text(encoding="utf-8")).get(
            "warnings", []):
        print(f"WARNING from the AI reviewer: {warning}")
    show(folder / "thumbnail.png")
    show(video)
    print(CHECKLIST)
    answer = ask("Decision: ").strip()
    if answer not in ("APPROVE", "REJECT"):
        print("No decision. Nothing changed.")
        return None
    if [db.file_sha256(f) for f in files] != shown:
        raise ValueError("the video changed during the review: review it again")
    reason = ask("Reason: ").strip() if answer == "REJECT" else ""
    if status is S.APPROVED:  # a new decision replaces the old approval
        db.set_status(conn, video_id, S.RENDERED)
    if answer == "APPROVE":
        db.approve(conn, video_id, *files)
    else:
        db.set_status(conn, video_id, S.REJECTED)
    stamp = datetime.now().isoformat(timespec="seconds")
    with open(folder / "reviews.log", "a", encoding="utf-8") as log:
        log.write(f"{stamp} {answer} sha256={'+'.join(shown)} {' '.join(reason.split())}\n")
    return db.get_status(conn, video_id)
