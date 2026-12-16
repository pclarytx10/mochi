"""Summary of the best matching English Wikipedia article."""
from plugins_func.register import register_function, ToolType
from plugins_func.functions.local_common import fetch, answer, describe

DESC = describe(
    "wiki_lookup",
    "Look up a person, place, thing or concept on Wikipedia.",
    {"topic": {"type": "string", "description": "What to look up."}},
    ["topic"],
)


@register_function("wiki_lookup", DESC, ToolType.SYSTEM_CTL)
async def wiki_lookup(conn, topic: str):
    params = {
        "action": "query", "format": "json", "generator": "search", "gsrsearch": topic, "gsrlimit": 1,
        "prop": "extracts", "exintro": 1, "explaintext": 1,
    }
    try:
        data = (await fetch("https://en.wikipedia.org/w/api.php", params)).json()
        page = next(iter(data["query"]["pages"].values()))
    except KeyError:
        return answer(f"Wikipedia has no article for: {topic}")
    except Exception as error:
        return answer(f"Wikipedia could not be reached ({type(error).__name__}).")
    return answer(f"Wikipedia article '{page['title']}':\n{page.get('extract', '')[:1800]}")
