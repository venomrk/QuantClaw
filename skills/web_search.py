"""QuantClaw Skill — Web Search
DuckDuckGo search with result extraction.
"""

import re
from typing import Any, Dict, List

import aiohttp


async def search(query: str, max_results: int = 5) -> List[Dict[str, str]]:
    """Search DuckDuckGo and return results."""
    url = "https://html.duckduckgo.com/html/"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                url,
                data={"q": query},
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=15),
            ) as resp:
                html = await resp.text()

        # Extract results from HTML
        results = []
        # Find result blocks
        snippets = re.findall(
            r'class="result__a"[^>]*href="([^"]*)"[^>]*>(.*?)</a>.*?class="result__snippet"[^>]*>(.*?)</span>',
            html,
            re.DOTALL,
        )

        for href, title, snippet in snippets[:max_results]:
            # Clean HTML tags
            clean_title = re.sub(r"<[^>]+>", "", title).strip()
            clean_snippet = re.sub(r"<[^>]+>", "", snippet).strip()
            # Extract actual URL from DuckDuckGo redirect
            actual_url = href
            url_match = re.search(r"uddg=([^&]+)", href)
            if url_match:
                from urllib.parse import unquote
                actual_url = unquote(url_match.group(1))

            results.append({
                "title": clean_title,
                "url": actual_url,
                "snippet": clean_snippet,
            })

        return results

    except Exception as e:
        return [{"title": "Search Error", "url": "", "snippet": str(e)}]


def format_results(results: List[Dict[str, str]]) -> str:
    """Format search results as readable text for the LLM."""
    if not results:
        return "No search results found."

    lines = ["WEB SEARCH RESULTS:"]
    for i, r in enumerate(results, 1):
        lines.append(f"\n[{i}] {r['title']}")
        lines.append(f"    URL: {r['url']}")
        lines.append(f"    {r['snippet']}")

    return "\n".join(lines)
