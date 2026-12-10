import sys
from ddgs import DDGS
from ddgs.exceptions import DDGSException, TimeoutException

VALID_TIMELIMITS = {"d", "w", "m", "y"}

WEB_SEARCH_TOOL = {
    "type": "function",
    "function": {
        "name": "web_search",
        "description": (
            "Search the web using DuckDuckGo for up-to-date information, recent news, "
            "facts, documentation, or anything that requires current/external knowledge. "
            "Returns titles, URLs, and text snippets."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Concise, effective search query.",
                },
                "timelimit": {
                    "type": "string",
                    "enum": ["d", "w", "m", "y"],
                    "description": (
                        "Optional recency filter: 'd' (past day), 'w' (past week), "
                        "'m' (past month), 'y' (past year). Omit if not time-sensitive."
                    ),
                },
            },
            "required": ["query"],
        },
    },
}


def web_search(
    query: str,
    timelimit: str | None = None,
    *,
    max_results: int = 5,
    region: str = "kr-ko",
    backend: str = "auto",
    timeout: int = 10,
    max_snippet_chars: int = 400,
) -> str:
    """Run a DuckDuckGo/DDGS text search and return LLM-friendly formatted results."""
    cleaned_query = (query or "").strip()
    if not cleaned_query:
        return "검색어가 비어 있습니다."

    valid_timelimit = timelimit if timelimit in VALID_TIMELIMITS else None

    try:
        with DDGS(timeout=timeout) as ddgs:
            results = ddgs.text(
                cleaned_query,
                region=region,
                timelimit=valid_timelimit,
                max_results=max_results,
                backend=backend,
            )
    except TimeoutException:
        return f"검색 시간 초과 ({timeout}초): '{cleaned_query}'"
    except DDGSException as e:
        if "No results found" in str(e):
            return f"'{cleaned_query}'에 대한 검색 결과가 없습니다."
        return f"검색 오류: {e}"
    except Exception as e:
        return f"검색 중 예기치 않은 오류 발생: {e}"

    if not results:
        return f"'{cleaned_query}'에 대한 검색 결과가 없습니다."

    lines = []
    for idx, item in enumerate(results, start=1):
        title = (item.get("title") or "").strip()
        href = (item.get("href") or item.get("url") or "").strip()
        body = (item.get("body") or item.get("snippet") or "").strip()
        if len(body) > max_snippet_chars:
            body = body[:max_snippet_chars].rstrip() + "..."
        lines.append(f"[{idx}] {title}\nURL: {href}\n{body}")

    return "\n\n".join(lines)


if __name__ == "__main__":
    test_query = " ".join(sys.argv[1:]).strip() or "오늘 서울 날씨"
    print(f"=== Query: {test_query} ===\n")
    print(web_search(test_query))
