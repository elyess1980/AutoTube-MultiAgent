"""AutoTube command line: topic ideas, script, video."""

import argparse
import json
import sys
from pathlib import Path

import yaml

from agents.specialists.research_agent.agent import (
    rate_topics,
    suggest_topics,
    suggest_trending,
    wiki_coverage,
)
from database import db
from governance.guardrails.safety import redact_secrets, setup_logging
from orchestration import stats as stats_report
from orchestration.approval import open_file
from orchestration.graph import add_sources, archive_attempt, build_graph
from orchestration.guided import auto_video, new_video
from orchestration.production import produce
from orchestration.publish import publish, review_and_publish
from orchestration.router import LLMError, ModelRouter
from tools.definitions import youtube_tool
from tools.definitions.http import ToolError
from tools.definitions.thumbnail_tool import make_thumbnail
from tools.definitions.voice_tool import load_voice

ROOT = Path(__file__).parent


def main() -> int:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--new", action="store_true", help="guided: topic to upload")
    group.add_argument("--auto", action="store_true",
                       help="scheduled: make one video, stop before review")
    group.add_argument("--suggest", action="store_true", help="propose topics")
    group.add_argument("--list", action="store_true",
                       help="every video, its status and why it stopped")
    group.add_argument("--topic", help="write a script for a new topic")
    group.add_argument("--resume", type=int, help="continue a video by its id")
    group.add_argument("--regenerate", type=int, help="rewrite a video's script from scratch")
    group.add_argument("--render", type=int, help="make the video of a reviewed script")
    group.add_argument("--review", type=int, help="watch a video, then approve or reject it")
    group.add_argument("--login", action="store_true", help="sign in to the YouTube channel")
    group.add_argument("--stats", action="store_true",
                       help="views of the published videos (read-only, no cost)")
    group.add_argument("--retry", type=int, help="make a failed video usable again")
    group.add_argument("--upload", type=int, help="upload an approved video as private")
    group.add_argument("--thumbnail", type=int, help="draw and open a video's thumbnail")
    parser.add_argument("--wide", action="store_true",
                        help="with --new/--auto/--suggest: wider topic search (Science and Education)")
    parser.add_argument("--trending", action="store_true",
                        help="with --new/--auto/--suggest: topics from what people read now")
    parser.add_argument("--sources", nargs="+", metavar="LINK",
                        help="with --resume: your own links (https) to read for missing facts")
    parser.add_argument("--preview", action="store_true", help="with --render: first section only")
    args = parser.parse_args()
    if args.sources and not args.resume:
        parser.error("--sources works with --resume ID")
    if args.trending and args.wide:
        parser.error("choose --trending or --wide, not both")
    setup_logging()
    rules = yaml.safe_load((ROOT / "governance/policies/rules.yaml").read_text(encoding="utf-8"))
    router = ModelRouter(rules["models"]["primary"], rules["models"]["fallback"])
    conn = db.connect()
    video_id = None

    def find_topics():
        return suggest_trending(router) if args.trending else suggest_topics(router, args.wide)

    try:
        if args.suggest:
            for topic in find_topics():
                used = " (already used)" if db.topic_key(topic) in {
                    r["topic_key"] for r in conn.execute("SELECT topic_key FROM videos")} else ""
                print(f"- {topic}{used}")
            return 0
        if args.list:
            for row in db.all_videos(conn):
                print(f"{row['id']:>3}  {row['status']:<10} {row['topic']}")
                if row["note"]:
                    print(f"     reason: {row['note']}")
            return 0
        if args.stats:
            rows = stats_report.report(ROOT / "output" / "videos")
            if not rows:
                print("No published video found (no upload.json yet).")
                return 0
            for row in rows:
                print(f"{row['views']:>6} views  {row['likes']:>4} likes  "
                      f"{row['comments']:>4} comments  {row['title'][:60]}")
            print(f"Saved: {ROOT / 'output' / 'stats.json'}")
            return 0
        if args.retry:
            folder = ROOT / "output" / "videos" / str(args.retry)
            db.retry(conn, args.retry)
            print(f"Video {args.retry} can run again. Next: main.py --resume {args.retry}")
            print(f"Its files are still in {folder}")
            return 0
        channel = rules["youtube"]["channel_title"]
        if args.new or args.auto:
            def write(video_id, folder):
                topic = conn.execute("SELECT topic FROM videos WHERE id = ?",
                                     (video_id,)).fetchone()["topic"]
                graph = build_graph(router, conn, rules["content"]["max_revision_rounds"],
                                rules["content"].get("llm_review", True))
                return graph.invoke({"video_id": video_id, "topic": topic,
                                     "folder": str(folder), "problems": []})["problems"]

            def render(video_id, folder):
                voice = load_voice(rules["voice"]["piper_model"])
                produce(conn, video_id, folder, voice, router)

            if args.auto:
                return auto_video(conn, ROOT / "output" / "videos",
                                  find_topics,
                                  lambda topics: rate_topics(router, topics, wiki_coverage),
                                  write, render)
            return new_video(conn, ROOT / "output" / "videos", channel,
                             find_topics,
                             lambda topics: rate_topics(router, topics, wiki_coverage),
                             write, render, review_and_publish)
        if args.login:
            youtube_tool.login()
            youtube_tool.require_channel(youtube_tool.access_token(), channel)
            print("Signed in to channel:", channel)
            return 0
        if args.upload:
            folder = ROOT / "output" / "videos" / str(args.upload)
            youtube_id = publish(conn, args.upload, folder, channel)
            print(f"Uploaded as PRIVATE: https://studio.youtube.com/video/{youtube_id}/edit")
            return 0
        if args.thumbnail:
            folder = ROOT / "output" / "videos" / str(args.thumbnail)
            script = json.loads((folder / "script.json").read_text(encoding="utf-8"))
            picture = folder / "thumbnail_preview.png"  # never touches approved files
            make_thumbnail(picture, script["title"], len(script["title"]))
            open_file(picture)
            print("Thumbnail:", picture)
            return 0
        if args.review:
            folder = ROOT / "output" / "videos" / str(args.review)
            youtube_id = review_and_publish(conn, args.review, folder, channel)
            if youtube_id:
                print(f"Uploaded as PRIVATE: https://studio.youtube.com/video/{youtube_id}/edit")
            return 0
        if args.render:
            folder = ROOT / "output" / "videos" / str(args.render)
            voice = load_voice(rules["voice"]["piper_model"])
            video = produce(conn, args.render, folder, voice, router, args.preview)
            print(f"Status: {db.get_status(conn, args.render)}")
            print("Video:", video)
            return 0
        if args.topic:
            video_id = db.add_topic(conn, args.topic)
        else:
            video_id = args.resume or args.regenerate
        row = conn.execute("SELECT topic FROM videos WHERE id = ?", (video_id,)).fetchone()
        if row is None:
            raise ValueError(f"unknown video: {video_id}")
        folder = ROOT / "output" / "videos" / str(video_id)
        if args.regenerate:
            db.reset_for_rewrite(conn, video_id)
            old = archive_attempt(folder)
            if old:
                print("Previous attempt kept in:", old)
        print(f"Video id: {video_id} (resume with: --resume {video_id})")
        if args.sources:
            added = add_sources(router, folder, row["topic"], args.sources)
            print(f"Facts added from your links: {added}")
        graph = build_graph(router, conn, rules["content"]["max_revision_rounds"],
                                rules["content"].get("llm_review", True))
        result = graph.invoke({"video_id": video_id, "topic": row["topic"],
                               "folder": str(folder), "problems": []})
        print(f"Status: {db.get_status(conn, video_id)}")
        for problem in result["problems"]:
            print("UNRESOLVED:", problem)
        print("Script:", folder / "script.md")
        if result["problems"]:
            print(f"To add your own sources: main.py --resume {video_id} --sources LINK1 LINK2")
        return 1 if result["problems"] else 0
    except (LLMError, ToolError, ValueError, PermissionError) as exc:
        print("STOPPED:", redact_secrets(str(exc)))
        if video_id:
            try:  # keep the reason after the window is closed
                db.fail(conn, video_id, str(exc))
                print(f"Video {video_id} marked FAILED. See it with: main.py --list")
            except (ValueError, PermissionError):
                pass  # already uploaded or already failed: the trace stays as it is
        if video_id and "--sources" in str(exc):
            print(f"Example: main.py --resume {video_id} --sources LINK1 LINK2")
        return 2
    finally:
        print(f"Tokens used: {router.tokens_used} | fallback used: {router.fallbacks_used}")
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
