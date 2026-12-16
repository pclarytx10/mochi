"""Web search through the SearXNG instance running beside this server."""
from plugins_func.register import register_function, ToolType
from plugins_func.functions.local_common import fetch, answer, describe

DESC = describe(
    "local_search",
    "Search the web for recent or specific facts you do not know.",
    {"query": {"type": "string", "description": "Search terms."}},
    ["query"],
)


@register_function("local_search", DESC, ToolType.SYSTEM_CTL)
async def local_search(conn, query: str):
    try:
        data = (await fetch("http://127.0.0.1:8888/search", {"q": query, "format": "json", "language": "en"})).json()
    except Exception as error:
        return answer(f"Search failed ({type(error).__name__}).")
    lines = [f"- {i}" for i in data.get("answers", [])[:2] if isinstance(i, str)]
    lines += [f"- {r.get('title', '')}: {(r.get('content') or '')[:300]}" for r in data.get("results", [])[:5]]
    if not lines:
        return answer(f"Search found nothing for: {query}")
    return answer(f"Search results for '{query}':\n" + "\n".join(lines))
