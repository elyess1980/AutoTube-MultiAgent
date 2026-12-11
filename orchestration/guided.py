"""One command for the whole cycle: choose a topic, script, video, review, upload.

Code only. The person chooses the topic and gives the approval; nothing here can do it for them.
"""

import re
from pathlib import Path

from agents.specialists.research_agent.agent import MIN_COVERAGE
from database import db
from orchestration.state import VideoStatus as S
from tools.definitions.text import plain

UNFINISHED = (S.IDEA, S.RESEARCHED, S.SCRIPTED, S.REVIEWED, S.RENDERED)


def show_topics(rated: list[dict], say=print) -> None:
    say("\nSujets proposés (avis d'une IA, pas une garantie) :\n")
    for number, item in enumerate(rated, 1):
        best = "   <== RECOMMANDÉ" if number == 1 and item["score"] > 0 else ""
        say(f"{number}. {plain(item['topic'])}{best}")
        if item["french"]:
            say(f"   {plain(item['french'])}")
        say(f"   Difficulté : {item['difficulty']} | Schémas : {item['visuals']}/5 | "
            f"{plain(item['reason'])}")
        chars = item.get("wiki", -1)
        if chars >= 0:
            say(f"   Wikipédia : {chars:,} caractères" + (
                "  <== ATTENTION : peu de sources, risque d'échec" if chars < MIN_COVERAGE else ""))
        say("")


def new_video(conn, videos: Path, channel: str, suggest, rate, write, render, publish_gate,
              ask=input, say=print) -> int:
    """Return the exit code. Each step is a function given by main.py."""
    marks = ",".join("?" * len(UNFINISHED))
    row = conn.execute(f"SELECT id, topic FROM videos WHERE status IN ({marks}) "
                       "ORDER BY id DESC LIMIT 1", UNFINISHED).fetchone()
    if row and ask(f"Vidéo {row['id']} non terminée : {row['topic']}\n"
                   "La reprendre ? (o/n) : ").strip().lower() == "o":
        return _finish(conn, row["id"], videos, channel, write, render, publish_gate, say)
    used = {row["topic_key"] for row in conn.execute("SELECT topic_key FROM videos")}
    topics = [t for t in suggest() if db.topic_key(t) not in used]
    if not topics:
        say("Aucun nouveau sujet. Relancez la commande.")
        return 1
    rated = rate(topics)
    show_topics(rated, say)
    answer = ask("Tapez le numéro du sujet (0 pour quitter) : ").strip()
    if not re.fullmatch(r"[1-9]", answer) or int(answer) > len(rated):
        say("Rien n'a été créé.")
        return 0
    video_id = db.add_topic(conn, plain(rated[int(answer) - 1]["topic"]))
    return _finish(conn, video_id, videos, channel, write, render, publish_gate, say)


def _finish(conn, video_id, videos, channel, write, render, publish_gate, say) -> int:
    """Continue from wherever the video stopped."""
    folder = videos / str(video_id)
    problems = []
    if db.get_status(conn, video_id) in (S.IDEA, S.RESEARCHED, S.SCRIPTED):
        say(f"\nVidéo numéro {video_id}. Étape 1/3 : écriture du texte...")
        problems = write(video_id, folder)
    if db.get_status(conn, video_id) not in (S.REVIEWED, S.RENDERED):
        for problem in problems:
            say(f"Problème : {problem}")
        say("Le texte n'a pas passé le contrôle. Pour réessayer, relancez --new et répondez o. "
            f"Pour réécrire depuis zéro : main.py --regenerate {video_id}")
        return 1
    if db.get_status(conn, video_id) is S.REVIEWED:
        say("\nÉtape 2/3 : création de la vidéo (plusieurs minutes)...")
        render(video_id, folder)
    say("\nÉtape 3/3 : à vous de regarder. Texte et sources : " + str(folder / "script.md"))
    youtube_id = publish_gate(conn, video_id, folder, channel)
    if youtube_id:
        say(f"Envoyée en PRIVÉ : https://studio.youtube.com/video/{youtube_id}/edit")
    else:
        say(f"Rien n'a été envoyé. Pour décider plus tard : uv run python main.py --review {video_id}")
    return 0


def auto_video(conn, videos: Path, suggest, rate, write, render, say=print) -> int:
    """Scheduled run: pick the best-rated topic, write and render, then STOP.

    Never reviews, approves or uploads: the person does that later with --new or --review.
    """
    marks = ",".join("?" * len(UNFINISHED))
    row = conn.execute(f"SELECT id, topic FROM videos WHERE status IN ({marks}) "
                       "ORDER BY id DESC LIMIT 1", UNFINISHED).fetchone()
    if row:
        say(f"Video {row['id']} is unfinished or waiting for review ({row['topic']}): nothing new made.")
        return 0
    used = {r["topic_key"] for r in conn.execute("SELECT topic_key FROM videos")}
    topics = [t for t in suggest() if db.topic_key(t) not in used]
    rated = [t for t in rate(topics) if t["score"] > 0] if topics else []
    if not rated:
        say("No rated topic: nothing made.")
        return 1
    video_id = db.add_topic(conn, plain(rated[0]["topic"]))
    folder = videos / str(video_id)
    say(f"Auto: video {video_id}: {plain(rated[0]['topic'])}")
    problems = write(video_id, folder)
    if db.get_status(conn, video_id) not in (S.REVIEWED, S.RENDERED):
        for problem in problems:
            say(f"Problem: {problem}")
        # so a failed script never blocks the next run, and the reason stays for --list
        db.fail(conn, video_id, "; ".join(problems) or "the script did not pass the checks")
        say(f"Video {video_id} marked FAILED (topic not reused). Reason: main.py --list")
        return 1
    if db.get_status(conn, video_id) is S.REVIEWED:
        render(video_id, folder)
    say(f"Video {video_id} is ready and WAITING for your review: main.py --review {video_id}")
    return 0
