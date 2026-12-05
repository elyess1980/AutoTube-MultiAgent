"""Voice -> slide plan (one LLM call per section) -> our own slides -> video. No upload."""

import hashlib
import json
import logging
from pathlib import Path

from agents.specialists.writer_agent.agent import plan_visuals
from database import db
from orchestration.state import VideoStatus as S
from tools.definitions.captions_tool import write_ass, write_srt
from tools.definitions.slides_tool import draw_section
from tools.definitions.video_tool import join_segments, render_segment
from tools.definitions.voice_tool import make_voice

log = logging.getLogger("production")
STYLE = "slides-3"
RENDERABLE = (S.REVIEWED, S.RENDERED, S.REJECTED)


def produce(conn, video_id: int, folder: Path, voice, router, preview: bool = False,
            size: tuple[int, int] = (1920, 1080)) -> Path:
    status = db.get_status(conn, video_id)
    allowed = (*RENDERABLE, S.APPROVED, S.UPLOADED) if preview else RENDERABLE
    if status not in allowed:  # a preview changes no status and no approved file
        raise ValueError(f"script is not ready for production (status: {status})")
    script = json.loads((folder / "script.json").read_text(encoding="utf-8"))
    sections = script["sections"][:1] if preview else script["sections"]
    work = folder / ("preview_work" if preview else "work")
    work.mkdir(exist_ok=True)

    segments, all_timings, offset = [], [], 0.0
    for number, section in enumerate(sections, 1):
        key = hashlib.sha256(json.dumps(
            [STYLE, script["title"], section["narration"], section["heading"], size]
        ).encode()).hexdigest()[:12]
        name = f"seg_{number}_{key}"
        done = work / f"{name}.json"
        if done.exists() and (work / f"{name}.mp4").exists():
            info = json.loads(done.read_text(encoding="utf-8"))
        else:
            log.info("section %d/%d: voice", number, len(sections))
            timings = make_voice(voice, section["narration"], work / f"{name}.wav")
            log.info("section %d/%d: slides", number, len(sections))
            plan_file = work / f"{name}.plan.json"  # saved: a rerun costs no tokens
            if plan_file.exists():
                scenes = json.loads(plan_file.read_text(encoding="utf-8"))
            else:
                scenes = plan_visuals(router, section["heading"], [t[2] for t in timings])
                if number == 1:  # open with the video title
                    scenes[0] = {"start": 1, "kind": "statement", "title": script["title"],
                                 "items": []}
                plan_file.write_text(json.dumps(scenes, indent=2), encoding="utf-8")
            pictures = draw_section(work, name, scenes, len(timings), number,
                                    len(script["sections"]))
            write_ass(work / f"{name}.ass", timings)
            log.info("section %d/%d: rendering", number, len(sections))
            render_segment(work, pictures, [b - a for a, b, _ in timings], f"{name}.wav",
                           f"{name}.ass", f"{name}.mp4", size)
            info = {"timings": timings, "scenes": scenes}
            done.write_text(json.dumps(info), encoding="utf-8")
        segments.append(f"{name}.mp4")
        all_timings += [(a + offset, b + offset, text) for a, b, text in info["timings"]]
        offset += info["timings"][-1][1]

    final = "preview.mp4" if preview else "video.mp4"
    join_segments(work, segments, final)
    target = folder / final
    (work / final).replace(target)
    if not preview:
        write_srt(folder / "captions.srt", all_timings)
        credits_info = {"visuals": "own-work (drawn by this program)", "voice": "Piper (AI voice)"}
        (folder / "credits.json").write_text(json.dumps(credits_info, indent=2), encoding="utf-8")
        if status is not S.RENDERED:
            if status is S.REJECTED:
                db.set_status(conn, video_id, S.SCRIPTED)
                db.set_status(conn, video_id, S.REVIEWED)
            db.set_status(conn, video_id, S.RENDERED)
    return target
