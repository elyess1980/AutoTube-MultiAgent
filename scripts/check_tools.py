"""Live check of every step 3 tool. Run: uv run --env-file .env python -m scripts.check_tools"""

from governance.guardrails.safety import redact_secrets, setup_logging
from tools.definitions import search_tool, visuals_tool
from tools.definitions.reader_tool import read_page
from tools.definitions.trending_tool import get_trending_topics


def check(name, action):
    try:
        print(f"OK    {name}: {action()}")
    except Exception as exc:  # noqa: BLE001 - report every failure
        print(f"FAIL  {name}: {type(exc).__name__}: {redact_secrets(str(exc))}")


def trending():
    stories = get_trending_topics(5)
    return f"{len(stories)} stories, first: {stories[0]['title']}"


def source(name):
    found = search_tool.SOURCES[name]("large language model", 3)
    return f"{len(found)} results, first: {found[0]['title']}"


def page():
    text = read_page("https://en.wikipedia.org/wiki/Large_language_model")
    return f"{len(text)} characters"


def video():
    clips = visuals_tool.search_videos("data center", 3)
    smallest = min(clips, key=lambda c: c["width"])
    path = visuals_tool.download_clip(smallest)
    return f"{len(clips)} clips, saved {path.name} ({path.stat().st_size // 1024} KB)"


def main():
    setup_logging()
    check("trending", trending)
    for name in search_tool.SOURCES:
        check(name, lambda name=name: source(name))
    check("read_page", page)
    check("pixabay", video)


if __name__ == "__main__":
    main()
