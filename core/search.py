"""
core/search.py — Bella Web Search Client (DuckDuckGo)

Queries DuckDuckGo directly using the duckduckgo-search library.
Returns either a URL (for UI-TARS to navigate) or text (written to Notepad).
"""

import logging
from dataclasses import dataclass
from typing import Literal

logger = logging.getLogger(__name__)

MAX_RESULTS = 5


@dataclass
class SearchResult:
    title:   str
    url:     str
    content: str
    engine:  str


@dataclass
class SearchResponse:
    """
    result_type:
        "url"   — navigate a browser to this URL
        "text"  — informational answer, write to Notepad
        "error" — search failed
    """
    result_type: Literal["url", "text", "error"]
    url:         str | None
    text:        str | None
    raw_results: list[SearchResult]
    query:       str


def web_search(query: str, prefer_url: bool = False) -> SearchResponse:
    """
    Search the web privately via DuckDuckGo.

    Returns SearchResponse with result_type "url", "text", or "error".
    """
    logger.info(f"Searching DuckDuckGo: '{query}'")

    try:
        from ddgs import DDGS
        
        with DDGS() as ddgs:
            raw_data = list(ddgs.text(query, max_results=MAX_RESULTS))
            
    except ImportError:
        logger.error("duckduckgo-search library not installed.")
        return SearchResponse(
            result_type="error",
            url=None,
            text="Search failed: duckduckgo-search library is missing. Run: pip install duckduckgo-search",
            raw_results=[],
            query=query,
        )
    except Exception as e:
        logger.error(f"DuckDuckGo search error: {e}")
        return SearchResponse(
            result_type="error",
            url=None,
            text=f"Search failed: {e}",
            raw_results=[],
            query=query,
        )

    results = _parse_results(raw_data)

    if not results:
        return SearchResponse(
            result_type="text",
            url=None,
            text=f"No results found for: {query}",
            raw_results=[],
            query=query,
        )

    if prefer_url or _looks_like_navigation(query, results[0]):
        logger.info(f"Search result type=URL: {results[0].url}")
        return SearchResponse(
            result_type="url",
            url=results[0].url,
            text=results[0].content,
            raw_results=results,
            query=query,
        )
    else:
        summary = _format_text_summary(query, results)
        return SearchResponse(
            result_type="text",
            url=results[0].url if results else None,
            text=summary,
            raw_results=results,
            query=query,
        )


def _parse_results(data: list[dict]) -> list[SearchResult]:
    results = []
    for item in data:
        results.append(SearchResult(
            title=item.get("title", ""),
            url=item.get("href", ""),
            content=item.get("body", ""),
            engine="duckduckgo",
        ))
    return results


def _looks_like_navigation(query: str, top: SearchResult) -> bool:
    """Heuristic: is this a navigation request vs. an info request?"""
    nav_kw  = {"open", "go to", "navigate", "play", "watch", "youtube",
                "channel", "website", "homepage", "login"}
    info_kw = {"price", "cost", "rate", "how much", "what is", "define",
               "who is", "when", "how many", "news", "weather", "score"}
    q = query.lower()
    for kw in info_kw:
        if kw in q:
            return False
    for kw in nav_kw:
        if kw in q:
            return True
    return any(d in top.url for d in [
        "youtube.com", "whatsapp.com", "gmail.com", "github.com",
        "stackoverflow.com", "wikipedia.org",
    ])


def _format_text_summary(query: str, results: list[SearchResult]) -> str:
    lines = [f"Search results for: {query}", "=" * 60]
    for i, r in enumerate(results, 1):
        lines.append(f"\n[{i}] {r.title}")
        lines.append(f"    URL: {r.url}")
        if r.content:
            lines.append(f"    {r.content[:300]}")
            
    raw_text = "\n".join(lines)
    
    # Generate an AI summary of the results
    try:
        import ollama
        logger.info("Asking Ollama to summarize search results...")
        prompt = (
            "Based on these search results, write a 2-3 sentence summary in plain English. "
            "Be concise and factual. Focus only on the key information the user asked about.\n\n"
            f"Query: {query}\n\nSearch Results:\n{raw_text}"
        )
        
        response = ollama.chat(
            model="qwen2.5:7b",
            messages=[{"role": "user", "content": prompt}],
            options={"temperature": 0.3}
        )
        summary = response["message"]["content"].strip()
        
        lines.append("\n" + "=" * 60)
        lines.append("[SUMMARY]")
        lines.append(summary)
    except ImportError:
        logger.warning("Ollama library not installed, skipping summary.")
    except Exception as e:
        logger.error(f"Failed to get summary from Ollama: {e}")
        
    return "\n".join(lines)


def search_available() -> bool:
    """Return True if ddgs is installed."""
    try:
        import ddgs
        return True
    except ImportError:
        return False


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    if not search_available():
        print("[search] ddgs not installed — run: pip install ddgs")
    else:
        result = web_search("current gold price in India")
        print(f"Type: {result.result_type}\n{result.text[:400]}")
