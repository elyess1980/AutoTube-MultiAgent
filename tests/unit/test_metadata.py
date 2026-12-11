import json

from orchestration.metadata import build_metadata, chapters


def script(tmp_path, sections=4):
    folder = tmp_path / "v"
    (folder / "work").mkdir(parents=True)
    (folder / "script.json").write_text(json.dumps({
        "title": "How a Quadcopter Hovers",
        "sections": [{"heading": f"Part {n}", "narration": "word " * 60, "claims": []}
                     for n in range(1, sections + 1)]}), encoding="utf-8")
    for number in range(1, sections + 1):
        (folder / "work" / f"seg_{number}_abcdef.json").write_text(json.dumps(
            {"timings": [[0.0, 30.0, "a"]]}), encoding="utf-8")
    return folder


def test_chapters_start_at_zero_and_follow_the_real_durations(tmp_path):
    folder = script(tmp_path)
    found = chapters(folder, json.loads((folder / "script.json").read_text())["sections"])
    assert found[:2] == ["", "Chapters:"]
    assert found[2].startswith("00:00") and found[3].startswith("00:30")


def test_no_chapter_is_guessed_without_a_rendered_video(tmp_path):
    folder = script(tmp_path)
    (folder / "work" / "seg_2_abcdef.json").unlink()
    sections = json.loads((folder / "script.json").read_text())["sections"]
    assert chapters(folder, sections) == []


def test_metadata_holds_the_value_line_and_the_chapters(tmp_path):
    folder = script(tmp_path)
    metadata = build_metadata(folder)
    assert "every diagram is drawn by this program" in metadata["description"].lower()
    assert "Chapters:" in metadata["description"]
    assert (folder / "thumbnail.png").exists()
