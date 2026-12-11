"""The only place that says which agent may use which tool."""

from tools.definitions.duplicate_tool import check_duplicate
from tools.definitions.reader_tool import read_page
from tools.definitions.search_tool import web_search
from tools.definitions.trending_tool import (
    get_news_headlines,
    get_trending_topics,
    get_youtube_trends,
    get_youtube_trends_wide,
)

TOOLS = {
    "get_trending_topics": get_trending_topics,
    "get_news_headlines": get_news_headlines,
    "get_youtube_trends": get_youtube_trends,
    "get_youtube_trends_wide": get_youtube_trends_wide,
    "web_search": web_search,
    "read_page": read_page,
    "check_duplicate": check_duplicate,
}
AGENT_TOOLS = {
    "research_agent": (
        "get_youtube_trends", "get_youtube_trends_wide", "get_trending_topics", "get_news_headlines", "web_search",
        "read_page", "check_duplicate",
    ),
    "writer_agent": (),
    "review_agent": ("read_page",),
}


def get_tools(agent: str) -> dict:
    return {name: TOOLS[name] for name in AGENT_TOOLS[agent]}
