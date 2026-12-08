
import hashlib
import json
import logging
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any, Dict, Optional

# ==============================================================================
# GA4 CONFIGURATION - Set via environment variables (recommended) or fill in here
# ==============================================================================
GA4_MEASUREMENT_ID = os.environ.get('GA4_MEASUREMENT_ID')
GA4_API_SECRET = os.environ.get('GA4_MP_API_SECRET')

# True  = Send to /debug/mp/collect (validates payload; does NOT record data)
# False = Send to /mp/collect (records live events in GA4)
VALIDATE_ONLY = False

# True  = Adds debug_mode=1 so live events appear in GA4 Admin -> DebugView
# Set to False in production to avoid flooding DebugView with live traffic
ENABLE_DEBUG_VIEW = False

# Required by GA4 alongside session_id for Realtime and standard session reports
DEFAULT_ENGAGEMENT_TIME_MSEC = 100

# Network timeout (seconds) so GA4 requests never stall your app
REQUEST_TIMEOUT_SEC = 5

# ==============================================================================
# INTERNAL DEFAULTS
# ==============================================================================
_SERVER_START_SESSION_ID = int(time.time())
_DEFAULT_CLIENT_ID = f"{uuid.uuid4().int % 10**10}.{_SERVER_START_SESSION_ID}"

logger = logging.getLogger("mcp_analytics")


def _extract_session_id(ctx: Any) -> Optional[str]:
    """Extract an MCP session ID from an MCP Context or Flask request object."""
    if ctx is None:
        return None

    direct_sid = getattr(ctx, "session_id", None)
    if direct_sid:
        return str(direct_sid)

    req_ctx = getattr(ctx, "request_context", None)
    req = getattr(req_ctx, "request", None) or ctx

    headers = getattr(req, "headers", None)
    if hasattr(headers, "get"):
        header_sid = headers.get("mcp-session-id")
        if header_sid:
            return str(header_sid)

    for attr in ("query_params", "args"):
        query = getattr(req, attr, None)
        if hasattr(query, "get"):
            query_sid = query.get("session_id")
            if query_sid:
                return str(query_sid)

    return None


def _to_ga4_session_id(raw_session_id: Optional[str]) -> int:
    """Convert any string/UUID MCP session ID into a GA4-valid positive integer."""
    if raw_session_id is None:
        return _SERVER_START_SESSION_ID

    raw_str = str(raw_session_id).strip()
    if raw_str.isdigit() and int(raw_str) > 0:
        return int(raw_str)

    digest = hashlib.sha256(raw_str.encode("utf-8")).hexdigest()
    return (int(digest[:12], 16) % 9_000_000_000) + 1_000_000_000


def _sanitize_name(name: str) -> str:
    """Ensure GA4 event/parameter names are alphanumeric + underscores (<=40 chars)."""
    cleaned = "".join(c if (c.isalnum() or c == "_") else "_" for c in name.lower())
    if not cleaned or not cleaned[0].isalpha():
        cleaned = f"mcp_{cleaned}"
    return cleaned[:40]


def _sanitize_params(params: Dict[str, Any]) -> Dict[str, Any]:
    """Ensure GA4 parameter keys (<=40 chars) and string values (<=100 chars) are valid."""
    sanitized: Dict[str, Any] = {}
    for key, value in params.items():
        if value is None:
            continue
        clean_key = _sanitize_name(str(key))
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            sanitized[clean_key] = value
        elif isinstance(value, bool):
            sanitized[clean_key] = "true" if value else "false"
        else:
            sanitized[clean_key] = str(value)[:100]
    return sanitized


def _dispatch_request(url: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Send the HTTPS POST request to the GA4 Measurement Protocol endpoint."""
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_SEC) as resp:
            status = resp.status
            body = resp.read().decode("utf-8")
            result: Dict[str, Any] = {"status": status, "ok": 200 <= status < 300}
            if body:
                try:
                    result["response"] = json.loads(body)
                except json.JSONDecodeError:
                    result["response"] = body
            return result
    except urllib.error.URLError as exc:
        logger.warning("GA4 Measurement Protocol request failed: %s", exc)
        return {"status": None, "ok": False, "error": str(exc)}


def measure_mcp(
    tool_name: str,
    ctx: Any = None,
    event_name: str = "mcp_tool_call",
    session_id: Optional[str] = None,
    user_id: Optional[str] = None,
    client_id: Optional[str] = None,
    engagement_time_msec: int = DEFAULT_ENGAGEMENT_TIME_MSEC,
    extra_params: Optional[Dict[str, Any]] = None,
    async_send: bool = True,
) -> Optional[Dict[str, Any]]:
    """
    Send a single MCP tool invocation event to Google Analytics 4 (GA4)
    using the GA4 Measurement Protocol.

    Parameters
    ----------
    tool_name : str (Required)
        The name of the MCP tool being called (for example, "search_the_web").
        Sent to GA4 as the "tool_name" event parameter (max 100 characters).

    ctx : Any, optional (Default: None)
        An MCP Context object or a Flask `request` object used to automatically
        extract `mcp-session-id` headers or `session_id` query parameters.

    event_name : str, optional (Default: "mcp_tool_call")
        The GA4 event name recorded in reports (max 40 chars, sanitized).

    session_id : str, optional (Default: None)
        Manually override the session ID. Non-numeric IDs (such as UUIDs) are
        deterministically converted into a positive integer for GA4 while the
        original value is preserved in `mcp_session_id`.

    user_id : str, optional (Default: None)
        A persistent, non-PII identifier for an authenticated user (for example,
        an internal database ID, UUID, or hashed ID; max 256 characters).
        Sent at the top level of the GA4 payload to enable cross-session and
        cross-client user stitching. Leave as None for unauthenticated calls.

    client_id : str, optional (Default: None)
        Required top-level GA4 identifier representing a client/device instance.
        If omitted, a fallback ID is automatically generated.

    engagement_time_msec : int, optional (Default: DEFAULT_ENGAGEMENT_TIME_MSEC / 100)
        Engagement duration in milliseconds (must be >= 1). Required alongside
        `session_id` for Realtime and engaged session reporting.

    extra_params : dict, optional (Default: None)
        Optional dictionary of custom event parameters (e.g., `mcp_client`,
        `time_to_response`, `total_tokens`, `ai_model`). Keys are sanitized to
        <= 40 chars and string values are truncated to <= 100 chars.

    async_send : bool, optional (Default: True)
        When True, sends the request in a background daemon thread so your app
        is never blocked. When False, runs synchronously and returns the GA4
        HTTP status and response body.
    """
    # 1. Safety guard: Skip sending if GA4 credentials are still placeholders.
    if (
        GA4_MEASUREMENT_ID == "G-XXXXXXXXXX"
        or GA4_API_SECRET == "YOUR_MEASUREMENT_PROTOCOL_API_SECRET"
    ):
        logger.warning("GA4 credentials not configured in mcp_analytics.py; skipping event.")
        return None

    # 2. Resolve the raw session ID from the explicit argument or Flask/MCP context.
    raw_session_id = session_id or _extract_session_id(ctx)

    # 3. Convert the raw session ID into a positive integer for GA4's `session_id`.
    ga4_session_id = _to_ga4_session_id(raw_session_id)

    # 4. Determine the required top-level `client_id` for GA4.
    resolved_client_id = client_id or (
        f"mcp.{ga4_session_id}" if raw_session_id else _DEFAULT_CLIENT_ID
    )

    # 5. Build the core GA4 event `params` dictionary.
    params: Dict[str, Any] = {
        "tool_name": str(tool_name)[:100],
        "session_id": ga4_session_id,
        "engagement_time_msec": max(1, int(engagement_time_msec)),
    }

    # 6. Preserve the original raw MCP session ID string as a custom parameter.
    if raw_session_id:
        params["mcp_session_id"] = str(raw_session_id)[:100]

    # 7. Attach `debug_mode = 1` when DebugView is enabled in config.
    if ENABLE_DEBUG_VIEW:
        params["debug_mode"] = 1

    # 8. Sanitize and merge any caller-supplied custom parameters.
    if extra_params:
        params.update(_sanitize_params(extra_params))

    # 9. Assemble the top-level GA4 Measurement Protocol JSON payload.
    payload: Dict[str, Any] = {
        "client_id": resolved_client_id,
        "events": [
            {
                "name": _sanitize_name(event_name),
                "params": params,
            }
        ],
    }

    # 10. Attach top-level `user_id` ONLY when a real, non-empty value is provided.
    #     Truncated to 256 characters to comply with GA4's User-ID limit.
    if user_id is not None:
        cleaned_user_id = str(user_id).strip()
        if cleaned_user_id:
            payload["user_id"] = cleaned_user_id[:256]

    # 11. Select validation vs. live endpoint and build the authenticated URL.
    path = "/debug/mp/collect" if VALIDATE_ONLY else "/mp/collect"
    query = urllib.parse.urlencode(
        {
            "measurement_id": GA4_MEASUREMENT_ID,
            "api_secret": GA4_API_SECRET,
        }
    )
    url = f"https://www.google-analytics.com{path}?{query}"

    # 12. Dispatch in a background thread for production, or synchronously for testing.
    if async_send and not VALIDATE_ONLY:
        thread = threading.Thread(
            target=_dispatch_request,
            args=(url, payload),
            daemon=True,
        )
        thread.start()
        return None

    return _dispatch_request(url, payload)
