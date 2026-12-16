"""Headlines from English RSS feeds."""
import re
import xml.etree.ElementTree as ET

from plugins_func.register import register_function, ToolType
from plugins_func.functions.local_common import fetch, answer, describe

FEEDS = {
    "top": ["https://feeds.npr.org/1001/rss.xml", "https://feeds.bbci.co.uk/news/rss.xml"],
    "world": ["https://feeds.bbci.co.uk/news/world/rss.xml"],
    "technology": ["https://feeds.bbci.co.uk/news/technology/rss.xml"],
    "business": ["https://feeds.bbci.co.uk/news/business/rss.xml"],
}

DESC = describe(
    "local_news",
    "Get current news headlines.",
    {"topic": {"type": "string", "enum": list(FEEDS), "description": "News section, default top."}},
)


async def headlines(topic="top", per_feed=5):
    lines = []
    for url in FEEDS.get(topic, FEEDS["top"]):
        try:
            root = ET.fromstring((await fetch(url)).content)
        except Exception:
            continue
        for item in root.findall("./channel/item")[:per_feed]:
            lines.append(f"- {item.findtext('title', '')}: {re.sub(r'<[^>]+>', ' ', item.findtext('description', ''))[:200]}")
    return lines


@register_function("local_news", DESC, ToolType.SYSTEM_CTL)
async def local_news(conn, topic: str = "top"):
    lines = await headlines(topic)
    if not lines:
        return answer("The news feeds could not be reached.")
    return answer("Current headlines. Mention the three most important:\n" + "\n".join(lines))
