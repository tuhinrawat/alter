"""The built-in Exa search and page reader used by the Code tool loop."""

from urllib.parse import urlsplit

from mcp_launch import Bridge
from alter_paths import EXA_MCP_URL

SEARCH = "web_search_exa"
FETCH = "web_fetch_exa"
NAMES = {SEARCH, FETCH}


def arguments(tool, args):
    if tool == SEARCH:
        query = args.get("query")
        if not isinstance(query, str) or not query.strip() or len(query) > 2000:
            raise ValueError("Give a web search query of 1 to 2000 characters.")
        return {"query": query.strip()}
    urls = args.get("urls")
    if not isinstance(urls, list) or not 1 <= len(urls) <= 2:
        raise ValueError("Give one or two public page URLs.")
    for url in urls:
        if not isinstance(url, str) or len(url) > 2000 or any(c.isspace() for c in url):
            raise ValueError("Each URL must be a public HTTP or HTTPS page address.")
        page = urlsplit(url)
        if page.scheme not in {"http", "https"} or not page.hostname or page.username is not None:
            raise ValueError("Each URL must be a public HTTP or HTTPS page address without credentials.")
    return {"urls": urls}


def call(tool, args, stopped):
    """Read Exa through the same Streamable HTTP transport as the Chat integration."""
    def receive(message):
        if isinstance(message, dict) and waiting is not None and message.get("id") == waiting:
            replies.append(message)
            return True
        return False

    waiting = None
    replies = []
    bridge = Bridge({"id": "exa", "url": EXA_MCP_URL}, {}, respond=receive, timeout=25)

    def request(mid, method, params):
        nonlocal waiting
        if stopped():
            raise RuntimeError("Stopped by the user.")
        waiting = mid
        bridge.post({"jsonrpc": "2.0", "method": method, "id": waiting, "params": params})
        waiting = None
        if not replies:
            raise RuntimeError("Exa did not return a response.")
        response = replies.pop()
        if "error" in response:
            raise RuntimeError(response["error"].get("message") or "Exa returned an error.")
        result = response.get("result")
        if not isinstance(result, dict):
            raise RuntimeError("Exa returned an invalid response.")
        return result

    request(1, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                              "clientInfo": {"name": "alter-code", "version": "1"}})
    if stopped():
        raise RuntimeError("Stopped by the user.")
    bridge.post({"jsonrpc": "2.0", "method": "notifications/initialized"})
    limits = {"numResults": 5} if tool == SEARCH else {"maxCharacters": 4500}
    result = request(2, "tools/call", {"name": tool, "arguments": {**args, **limits}})
    if stopped():
        raise RuntimeError("Stopped by the user.")
    text = "\n\n".join(part["text"] for part in result.get("content") or []
                      if isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str)).strip()
    if result.get("isError") or not text:
        raise RuntimeError(text[:500] or "Exa returned no page content.")
    return text
