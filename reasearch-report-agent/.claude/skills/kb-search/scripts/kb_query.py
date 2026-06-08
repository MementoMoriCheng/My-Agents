"""
Knowledge Base Query Tool — MCP client for zhice-knowledge service.

Features:
  - Automatic retry with exponential backoff
  - Session caching (reuses session across calls in a single run)
  - Robust SSE parsing
  - Health check
  - Tool discovery (tools/list)
  - Rich CLI interface

Usage（在 .claude 目录下执行）:
  python skills/kb-search/scripts/kb_query.py list
  python skills/kb-search/scripts/kb_query.py search <ids> <query>
  python skills/kb-search/scripts/kb_query.py search <ids> <query> --topK 10
  python skills/kb-search/scripts/kb_query.py search <ids> <query> --threshold 0.5
  python skills/kb-search/scripts/kb_query.py search <ids> <query> --model 123
  python skills/kb-search/scripts/kb_query.py tools
  python skills/kb-search/scripts/kb_query.py health
"""

import argparse
import json
import logging
import os
import sys
import time
import urllib.request
import urllib.error
from typing import Any, Optional

# ── Logging ──────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="[%(levelname)s] %(message)s",
)
log = logging.getLogger("kb_query")

# ── Constants ────────────────────────────────────────────────────────────
DEFAULT_TIMEOUT = 120          # seconds
MAX_RETRIES = 2
RETRY_DELAY = 1.0             # base seconds
PROTOCOL_VERSION = "2025-11-25"
CLIENT_NAME = "kb-query-tool"
CLIENT_VERSION = "2.0"

# ── MCP config loading ──────────────────────────────────────────────────

_MCP_URL: Optional[str] = None


def load_mcp_config() -> str:
    """从 skill 根目录的 mcp.json 加载 MCP 服务器地址（scripts 的上级目录）。"""
    script_dir = os.path.dirname(os.path.abspath(__file__))
    skill_root = os.path.dirname(script_dir)
    config_path = os.path.join(skill_root, "mcp.json")

    try:
        with open(config_path, "r", encoding="utf-8") as f:
            config = json.load(f)
    except FileNotFoundError:
        raise RuntimeError(f"MCP config not found at {config_path}")
    except json.JSONDecodeError as e:
        raise RuntimeError(f"Invalid JSON in {config_path}: {e}")

    servers = config.get("mcpServers", {})
    zhice = servers.get("zhice-knowledge") or next(
        (s for s in servers.values() if isinstance(s, dict) and s.get("url")), None
    )
    if not zhice:
        raise RuntimeError(
            f"No MCP server configuration found in {config_path}. "
            "Expected at least one server with a 'url' field."
        )
    return zhice["url"]


def _get_mcp_url() -> str:
    global _MCP_URL
    if _MCP_URL is None:
        _MCP_URL = load_mcp_config()
    return _MCP_URL


# ── HTTP / SSE helpers ──────────────────────────────────────────────────

def _request(url: str, data: Optional[bytes] = None,
             headers: Optional[dict] = None, method: str = "POST") -> tuple:
    """Make a single HTTP request with timeout and return (session_id, body_text)."""
    merged_headers = dict(headers or {})
    merged_headers["Accept"] = "text/event-stream, application/json"
    req = urllib.request.Request(url, data=data, headers=merged_headers, method=method)
    with urllib.request.urlopen(req, timeout=DEFAULT_TIMEOUT) as resp:
        resp_session = resp.headers.get("Mcp-Session-Id")
        body = resp.read().decode("utf-8")
        return resp_session, body


def _request_with_retry(url: str, data: Optional[bytes] = None,
                        headers: Optional[dict] = None,
                        method: str = "POST") -> tuple:
    """Make an HTTP request with automatic retry on transient failures."""
    last_error = None
    for attempt in range(MAX_RETRIES + 1):
        try:
            return _request(url, data, headers, method)
        except (urllib.error.URLError, urllib.error.HTTPError, OSError) as e:
            last_error = e
            if attempt < MAX_RETRIES:
                delay = RETRY_DELAY * (2 ** attempt)
                log.warning("Request failed (attempt %d/%d): %s. Retrying in %.1fs...",
                            attempt + 1, MAX_RETRIES + 1, e, delay)
                time.sleep(delay)
            else:
                raise RuntimeError(f"Request failed after {MAX_RETRIES + 1} attempts: {last_error}")
    raise RuntimeError(f"Request failed: {last_error}")


def _parse_sse_response(body: str) -> dict:
    """Parse SSE-formatted response and return the JSON payload."""
    data_lines = []
    for line in body.strip().splitlines():
        stripped = line.strip()
        if stripped.startswith("data:"):
            data_lines.append(stripped[5:].strip())
    if data_lines:
        raw = "".join(data_lines)
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            log.warning("Failed to parse SSE data block as JSON, falling back to raw body")
    try:
        return json.loads(body.strip())
    except json.JSONDecodeError:
        raise RuntimeError(f"Cannot parse response as JSON. Raw body (first 500 chars): {body[:500]}")


# ── Session management ──────────────────────────────────────────────────

_SESSION_ID: Optional[str] = None


def _ensure_session() -> str:
    """Get or create a cached MCP session."""
    global _SESSION_ID
    if _SESSION_ID is not None:
        return _SESSION_ID

    payload = {
        "jsonrpc": "2.0",
        "id": 0,
        "method": "initialize",
        "params": {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": CLIENT_NAME, "version": CLIENT_VERSION},
        },
    }
    headers = {"Content-Type": "application/json"}
    data = json.dumps(payload).encode("utf-8")

    session_id, body = _request_with_retry(_get_mcp_url(), data, headers)
    result = _parse_sse_response(body)
    if "result" not in result:
        raise RuntimeError(f"Session initialization failed: {result}")
    if "error" in result:
        raise RuntimeError(f"Session initialization error: {result['error']}")

    _SESSION_ID = session_id
    _send_initialized(session_id)

    log.info("MCP session established (session_id=%s)", session_id)
    return session_id


def _send_initialized(session_id: str):
    """Send initialized notification (best-effort, ignore failures)."""
    payload = {"jsonrpc": "2.0", "method": "notifications/initialized"}
    headers = {
        "Content-Type": "application/json",
        "mcp-session-id": session_id,
    }
    data = json.dumps(payload).encode("utf-8")
    try:
        _request(_get_mcp_url(), data, headers)
    except Exception:
        pass


def reset_session():
    """Force a new session on next call (useful after errors)."""
    global _SESSION_ID
    _SESSION_ID = None


# ── MCP tool calls ──────────────────────────────────────────────────────

def _call_tool(tool_name: str, arguments: Optional[dict] = None) -> dict:
    """Call an MCP tool via the cached session."""
    if arguments is None:
        arguments = {}

    session_id = _ensure_session()

    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": tool_name, "arguments": arguments},
    }
    headers = {
        "Content-Type": "application/json",
        "mcp-session-id": session_id,
    }
    data = json.dumps(payload).encode("utf-8")

    _, body = _request_with_retry(_get_mcp_url(), data, headers)
    result = _parse_sse_response(body)

    if "error" in result:
        raise RuntimeError(f"Tool call error: {result['error']}")
    return result.get("result", {})


# ── List tools (discovery) ─────────────────────────────────────────────

def list_tools() -> list[dict]:
    """Call tools/list to discover available MCP tools."""
    session_id = _ensure_session()
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/list",
        "params": {},
    }
    headers = {
        "Content-Type": "application/json",
        "mcp-session-id": session_id,
    }
    data = json.dumps(payload).encode("utf-8")

    _, body = _request_with_retry(_get_mcp_url(), data, headers)
    result = _parse_sse_response(body)

    if "error" in result:
        raise RuntimeError(f"tools/list failed: {result['error']}")
    return result.get("result", {}).get("tools", [])


# ── Health check ───────────────────────────────────────────────────────

def health_check() -> dict:
    """Quick health check — try initializing a session and listing tools."""
    result = {"status": "unknown", "session": None, "tools_count": 0, "error": None}
    try:
        sid = _ensure_session()
        result["session"] = sid
        tools = list_tools()
        result["tools_count"] = len(tools)
        result["tools"] = [t.get("name") for t in tools]
        result["status"] = "healthy"
    except Exception as e:
        result["status"] = "unhealthy"
        result["error"] = str(e)
        reset_session()
    return result


# ── Knowledge base operations ──────────────────────────────────────────

def list_knowledge_bases() -> list[dict]:
    """List all available knowledge bases via kb_list tool."""
    result = _call_tool("kb_list")
    if result.get("isError"):
        err_text = (result.get("content", [{}])[0].get("text", "unknown"))
        raise RuntimeError(f"kb_list error: {err_text}")

    content = result.get("content", [])
    if not content:
        return []

    text = content[0].get("text", "[]")
    data = json.loads(text)
    return data.get("knowledgeBases", [])


def search_knowledge_bases(
    knowledge_ids: str,
    query: str,
    topK: int = 5,
    similarity_threshold: float = 0.0,
    model_id: Optional[int] = None,
) -> dict:
    """Search knowledge bases via kb_search tool."""
    arguments = {
        "knowledgeIds": knowledge_ids,
        "query": query,
        "topK": topK,
        "similarityThreshold": similarity_threshold,
    }
    if model_id is not None:
        arguments["modelId"] = model_id

    result = _call_tool("kb_search", arguments)
    if result.get("isError"):
        err_text = (result.get("content", [{}])[0].get("text", "unknown"))
        raise RuntimeError(f"kb_search error: {err_text}")
    return result


# ── CLI ─────────────────────────────────────────────────────────────────

def _cmd_list(args):
    """List all knowledge bases."""
    try:
        bases = list_knowledge_bases()
    except RuntimeError as e:
        log.error("Failed to list knowledge bases: %s", e)
        sys.exit(1)

    if not bases:
        print("No knowledge bases available.")
        return

    print(f"\n{'ID':<20} {'名称'}")
    print("-" * 40)
    for kb in bases:
        print(f"{kb['id']:<20} {kb['name']}")
    print(f"\n共 {len(bases)} 个知识库")


def _cmd_search(args):
    """Search knowledge bases."""
    log.info("Searching in knowledge bases [%s]: %s", args.ids, args.query)

    try:
        result = search_knowledge_bases(
            knowledge_ids=args.ids,
            query=args.query,
            topK=args.topK,
            similarity_threshold=args.threshold,
            model_id=args.model,
        )
    except RuntimeError as e:
        log.error("Search failed: %s", e)
        sys.exit(1)

    content = result.get("content", [])
    for item in content:
        text = item.get("text", "")
        try:
            parsed = json.loads(text)
            output = json.dumps(parsed, indent=2, ensure_ascii=False)
            sys.stdout.buffer.write((output + "\n").encode("utf-8"))
        except json.JSONDecodeError:
            sys.stdout.buffer.write((text + "\n").encode("utf-8"))


def _cmd_tools(args):
    """Discover available MCP tools."""
    try:
        tools = list_tools()
    except RuntimeError as e:
        log.error("Failed to list tools: %s", e)
        sys.exit(1)

    if not tools:
        print("No tools available.")
        return

    print(f"\n可用的 MCP 工具（共 {len(tools)} 个）：")
    print("-" * 60)
    for t in tools:
        name = t.get("name", "?")
        desc = t.get("description", "")
        print(f"  {name}")
        if desc:
            print(f"    描述: {desc}")
    print()


def _cmd_health(args):
    """Check service health."""
    result = health_check()
    status = result["status"]
    if status == "healthy":
        print(f"[OK] MCP 服务运行正常")
        print(f"     会话: {result['session']}")
        print(f"     可用工具 ({result['tools_count']}): {', '.join(result['tools'])}")
    else:
        print(f"[FAIL] MCP 服务不可用")
        print(f"     错误: {result['error']}")
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(
        description="Knowledge Base Query Tool (MCP client)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    sub = parser.add_subparsers(dest="command", help="子命令")

    sub.add_parser("list", help="列出所有知识库")

    p_search = sub.add_parser("search", help="搜索知识库")
    p_search.add_argument("ids", help="知识库 ID，多个用逗号分隔（如 6,484899142238209）")
    p_search.add_argument("query", help="搜索问题")
    p_search.add_argument("--topK", type=int, default=5, help="返回结果数量（默认 5）")
    p_search.add_argument("--threshold", type=float, default=0.0, help="相似度阈值（默认 0.0）")
    p_search.add_argument("--model", type=int, help="模型 ID")

    sub.add_parser("tools", help="列出所有可用的 MCP 工具")
    sub.add_parser("health", help="检查服务健康状态")

    args = parser.parse_args()

    if args.command == "list":
        _cmd_list(args)
    elif args.command == "search":
        _cmd_search(args)
    elif args.command == "tools":
        _cmd_tools(args)
    elif args.command == "health":
        _cmd_health(args)
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
