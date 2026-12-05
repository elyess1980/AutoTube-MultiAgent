"""Human gate. Only a person typing in a terminal can approve, and only the file they were shown.

Code only: no model and no agent can reach this. There is no timeout and no automatic approval.
"""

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
Type APPROVE or REJECT in capital letters. Anything else: no decision.
"""


def open_file(path: Path) -> None:
    if os.name == "nt":
        os.startfile(path)  # default video player
    else:
        subprocess.run(["xdg-open", str(path)], check=False)


def review(conn, video_id: int, folder: Path, ask=input, show=open_file,
           interactive=None) -> S:
    status = db.get_status(conn, video_id)
    if status not in (S.RENDERED, S.APPROVED):
        raise ValueError(f"nothing to review (status: {status})")
    if not (sys.stdin.isatty() if interactive is None else interactive):
        raise ValueError("approval needs a person at the terminal")
    video = folder / "video.mp4"
    if not video.exists():
        raise ValueError(f"video file missing: {video}")
    metadata = build_metadata(folder)
    files = (video, folder / "metadata.json")
    shown = [db.file_sha256(f) for f in files]
    print(f"Video : {video}\nScript: {folder / 'script.md'}")
    print(f"\nTITLE: {metadata['title']}\n\nDESCRIPTION:\n{metadata['description']}")
    show(video)
    print(CHECKLIST)
    answer = ask("Decision: ").strip()
    if answer not in ("APPROVE", "REJECT"):
        print("No decision. Nothing changed.")
        return db.get_status(conn, video_id)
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
