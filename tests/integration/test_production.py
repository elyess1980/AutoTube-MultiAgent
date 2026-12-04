import json
import shutil
import subprocess
import wave

import pytest

from agents import schemas as sc
from agents.specialists.writer_agent.agent import plan_visuals
from database import db
from orchestration.production import produce
from orchestration.state import VideoStatus as S
from tools.definitions.captions_tool import write_srt
from tools.definitions.voice_tool import make_voice, split_sentences

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")


class FakeVoice:
    """One second of silence per piece."""

    def synthesize_wav(self, text, out):
        out.setframerate(22050)
        out.setsampwidth(2)
        out.setnchannels(1)
        out.writeframes(b"\x00\x00" * 22050)


def test_sentences_are_cut_to_caption_size():
    pieces = split_sentences("Short one. " + "word " * 30 + "end.")
    assert pieces[0] == "Short one."
    assert all(len(p.split()) <= 14 for p in pieces)
    assert sum(len(p.split()) for p in pieces) == 33


def test_voice_timings_and_srt(tmp_path):
    timings = make_voice(FakeVoice(), "First. Second.", tmp_path / "a.wav")
    assert [t[:2] for t in timings] == [(0.0, 1.0), (1.0, 2.0)]
    with wave.open(str(tmp_path / "a.wav")) as audio:
        assert audio.getnframes() == 44100
    write_srt(tmp_path / "c.srt", timings)
    assert "00:00:01,000 --> 00:00:02,000" in (tmp_path / "c.srt").read_text()


def test_special_hyphens_and_spaces_become_plain():
    assert split_sentences("Back\u2011propagation\u202fworks.") == ["Back-propagation works."]


def project(tmp_path, reviewed=True):
    conn = db.connect(":memory:")
    video_id = db.add_topic(conn, "How engines work")
    if reviewed:
        for status in (S.RESEARCHED, S.SCRIPTED, S.REVIEWED):
            db.set_status(conn, video_id, status)
    section = {"heading": "Intro: {x}", "narration": "An engine turns fuel into motion.",
               "visual_query": "engine"}
    (tmp_path / "script.json").write_text(json.dumps({"title": "T", "sections": [section] * 2}))
    return conn, video_id


def test_unreviewed_script_is_not_rendered(tmp_path):
    conn, video_id = project(tmp_path, reviewed=False)
    with pytest.raises(ValueError):
        produce(conn, video_id, tmp_path, FakeVoice(), None)


class SlideRouter:
    calls = 0

    def ask(self, system, user, schema, **kwargs):
        self.calls += 1
        return sc.VisualPlan(scenes=[sc.Scene(start=1, kind="flow", title="Engine",
                                              items=["fuel", "motion"])])


def test_slide_labels_must_come_from_the_narration():
    class Inventive:
        def ask(self, *args, **kwargs):
            return sc.VisualPlan(scenes=[
                sc.Scene(start=9, kind="flow", title="Invented by Tesla",
                         items=["fuel", "motion", "500 horsepower"])])

    scenes = plan_visuals(Inventive(), "Engines", ["An engine turns fuel into motion."])
    assert scenes == [{"start": 1, "kind": "flow", "title": "Engines",
                       "items": ["fuel", "motion"]}]


@needs_ffmpeg
def test_real_ffmpeg_render(tmp_path):
    conn, video_id = project(tmp_path)
    router = SlideRouter()
    preview = produce(conn, video_id, tmp_path, FakeVoice(), router, True, (640, 360))
    assert preview.name == "preview.mp4" and db.get_status(conn, video_id) is S.REVIEWED
    video = produce(conn, video_id, tmp_path, FakeVoice(), router, False, (640, 360))
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                            "-of", "csv=p=0", str(video)], capture_output=True, text=True,
                           check=True)
    assert abs(float(probe.stdout) - 2.0) < 0.2
    assert db.get_status(conn, video_id) is S.RENDERED
    assert (tmp_path / "captions.srt").exists() and (tmp_path / "credits.json").exists()
