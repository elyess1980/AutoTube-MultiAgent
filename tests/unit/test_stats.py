import json

from orchestration import stats


def fake(answer):
    def transport(method, url, headers, body):
        assert "id=" in url
        return 200, {}, json.dumps(answer).encode()

    return transport


def test_ids_come_from_the_upload_records(tmp_path):
    videos = tmp_path / "videos"
    (videos / "1").mkdir(parents=True)
    (videos / "1" / "upload.json").write_text(json.dumps({"state": "uploaded",
                                                          "youtube_id": "abc"}), encoding="utf-8")
    (videos / "2").mkdir()
    (videos / "2" / "upload.json").write_text(json.dumps({"state": "attempted"}), encoding="utf-8")
    assert stats.uploaded_ids(videos) == {1: "abc"}


def test_report_keeps_the_numbers_and_sorts_by_views(tmp_path):
    videos = tmp_path / "videos"
    for number, youtube_id in ((1, "abc"), (2, "def")):
        (videos / str(number)).mkdir(parents=True)
        (videos / str(number) / "upload.json").write_text(
            json.dumps({"state": "uploaded", "youtube_id": youtube_id}), encoding="utf-8")
    answer = {"items": [
        {"id": "abc", "snippet": {"title": "A"}, "statistics": {"viewCount": "5"}},
        {"id": "def", "snippet": {"title": "B"},
         "statistics": {"viewCount": "94", "likeCount": "1"}}]}
    rows = stats.report(videos, token="t", transport=fake(answer))
    assert [r["views"] for r in rows] == [94, 5]
    assert rows[0]["video"] == 2 and rows[0]["likes"] == 1
    assert json.loads((tmp_path / "stats.json").read_text(encoding="utf-8"))[0]["title"] == "B"
