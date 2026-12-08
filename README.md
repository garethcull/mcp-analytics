
# MCP Analytics for Google Analytics 4

Lightweight, privacy-focused, server-side analytics for measuring **Model Context Protocol (MCP)** server usage, powered by the **Google Analytics 4 Measurement Protocol** and a single zero-dependency Python file.

Built at [prototypr.ai](https://www.prototypr.ai) to measure which MCP tools AI clients (Claude, ChatGPT, Gemini, Cursor) are actually calling, how often they fail, and how fast they respond.

📖 **Full Step-by-Step Guide:** [How to Measure MCP Usage with Google Analytics](https://www.prototypr.ai/docs/guides/how-to-measure-mcp-usage-with-google-analytics)

---

## Why Use This?

- **Zero third-party dependencies:** Uses 100% Python built-in standard library modules. Nothing to `pip install` and nothing added to `requirements.txt`.
- **Non-blocking by default:** Sends GA4 requests in a background daemon thread (`async_send=True`) so analytics never add latency to your MCP tool responses.
- **Privacy-focused by design:** No IP addresses, no geographic location overrides, no browser cookies, and no raw user prompts or LLM completions leave your server.
- **No GCP Service Account needed:** Authenticates using only your GA4 Web Stream **Measurement ID** and **Measurement Protocol API Secret**.
- **Built-in payload validation:** Includes a `VALIDATE_ONLY` toggle using GA4's `/debug/mp/collect` endpoint to catch schema errors before going live.
- **Framework-agnostic:** Works with Flask, FastAPI, FastMCP, or any custom JSON-RPC Python MCP server.

---

## Quickstart

### 1. Get Your GA4 Credentials

1. Open [Google Analytics](https://www.google.com/analytics) and select your GA4 property.
2. Navigate to **Admin > Data collection and modification > Data streams** and click your **Web** data stream (choose **Web** even for a backend Python server).
3. Copy your **Measurement ID** (`G-XXXXXXXXXX`).
4. Scroll to **Measurement Protocol API secrets**, click **Create**, give it a nickname (e.g. `mcp-server`), and copy the generated **Secret value**.

### 2. Add `mcp_analytics.py` to Your Project

Download `mcp_analytics.py` into your MCP server directory and set your credentials as environment variables:

bash
export GA4_MEASUREMENT_ID="G-XXXXXXXXXX"
export GA4_MP_API_SECRET="your_measurement_protocol_api_secret"


### 3. Call `measure_mcp()` Inside Any MCP Tool

python
import mcp_analytics

def list_experiments_by_id():
    data = search_list_of_experiments()
    top_ranked_example = data[0]

    mcp_analytics.measure_mcp(
        tool_name="list_experiments_by_id",
        event_name="mcp_tool_call",
    )

    return top_ranked_example


Fire a test call to your MCP tool and open **Reports > Realtime** in Google Analytics 4 and you should see `mcp_tool_call` arrive within seconds.

---

## Tracking Sessions, Users, Custom Metrics, and Errors

### Sessions and Retention (`session_id` & `user_id`)

Both `session_id` and `user_id` are optional for testing, but strongly recommended in production to measure active users, tool retention, and multi-step tool chains across sessions:

python
mcp_analytics.measure_mcp(
    tool_name="list_experiments_by_id",
    event_name="mcp_tool_call",
    session_id="550e8400-e29b-41d4-a716-446655440000",
    user_id="usr_9f82a1c4",  # Always use a non-PII ID (never an email address)
)


> **Stateless MCP servers:** Non-numeric session IDs (such as UUIDs) are automatically hashed into GA4-compliant numeric session IDs while preserving the raw string in `mcp_session_id`. For a lightweight 30-minute sliding session example using Firebase Firestore (or Redis/Postgres), see the [Firebase Session Management walkthrough](https://www.prototypr.ai/docs/guides/how-to-measure-mcp-usage-with-google-analytics#firebase-session-management).

### Custom Dimensions and Metrics (`extra_params`)

Pass any additional dimensions (strings) or metrics (numbers) via `extra_params`:

python
mcp_analytics.measure_mcp(
    tool_name="list_experiments_by_id",
    event_name="mcp_tool_call",
    session_id="550e8400-e29b-41d4-a716-446655440000",
    user_id="usr_9f82a1c4",
    extra_params={
        "ai_model": "gpt-6.2-sol",
        "input_tokens": 100,
        "output_tokens": 400,
        "time_to_answer": 1.42,
    },
)

You'll need to add these custom dimensions and metrics in the Google Analytics Admin to capture this type of data.


### Error Tracking

Log failures inside your `except` block using `mcp_tool_call_error` and a short, PII-free `error_msg` (under 100 characters):

python
mcp_analytics.measure_mcp(
    tool_name="list_experiments_by_id",
    event_name="mcp_tool_call_error",
    session_id="550e8400-e29b-41d4-a716-446655440000",
    user_id="usr_9f82a1c4",
    extra_params={
        "error_msg": "experiment_fetch_timeout",
    },
)


---

## Recommended GA4 Taxonomy

Keep your GA4 property clean and easy to query by standardizing on a minimal event and parameter schema:

| Category | Name | Description |
| :--- | :--- | :--- |
| **Event (Key Event)** | `mcp_tool_call` | Successful MCP tool execution (mark as a **Key Event** in GA4) |
| **Event** | `mcp_tool_call_error` | Failed MCP tool execution |
| **Event** | `mcp_tools_list` | Client requested `tools/list` |
| **Event (Optional)** | `mcp_initialize` | Client performed `initialize` handshake |
| **Custom Dimension** | `tool_name` | MCP tool name (sent automatically by `measure_mcp()`) |
| **Custom Dimension** | `ai_model` | AI model associated with the tool call |
| **Custom Dimension** | `error_msg` | Short, non-PII error label for failed calls |
| **Custom Metric** | `input_tokens` | Input tokens processed (Unit: Standard) |
| **Custom Metric** | `output_tokens` | Output tokens generated (Unit: Standard) |
| **Custom Metric** | `time_to_answer` | Tool execution duration in seconds (Unit: Seconds) |

*Note: Register custom dimensions (Event scope) and custom metrics under **Admin > Data display > Custom definitions**. Custom definitions in GA4 are not retroactive.*

---

## `measure_mcp()` Parameter Reference

| Parameter | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `tool_name` | `str` | *Required* | Name of the MCP tool invoked (max 100 chars). |
| `ctx` | `Any` | `None` | Optional MCP Context or Flask `request` object to auto-extract `mcp-session-id`. |
| `event_name` | `str` | `"mcp_tool_call"` | GA4 event name (sanitized, max 40 chars). |
| `session_id` | `str` | `None` | Session ID string/UUID (deterministically converted to a GA4 numeric session ID). |
| `user_id` | `str` | `None` | Persistent, non-PII user identifier sent at the top level of the GA4 payload. |
| `client_id` | `str` | `None` | Optional GA4 top-level `client_id` (auto-generated if omitted). |
| `engagement_time_msec` | `int` | `100` | Engagement duration in milliseconds (>= 1), required by GA4 for Realtime/session attribution. |
| `extra_params` | `dict` | `None` | Custom dimensions (text) and metrics (numbers). Automatically sanitized and truncated to GA4 limits. |
| `async_send` | `bool` | `True` | Sends in a background daemon thread when `True`; blocks and returns HTTP status/response when `False`. |

---

## Testing & Going to Production

Because GA4's live endpoint (`/mp/collect`) always returns HTTP `204` even when payloads contain schema errors, validate locally before shipping:

1. Near the top of `mcp_analytics.py`, set `VALIDATE_ONLY = True` and fire a call with `async_send=False`. This sends to `/debug/mp/collect` and returns a validation report—confirm `"validationMessages": []`.
2. Flip `VALIDATE_ONLY = False` and temporarily set `ENABLE_DEBUG_VIEW = True` to verify live events in **Reports > Realtime** and **Admin > Data display > DebugView**. *(Standard GA4 reports take 24–48 hours to process new data.)*
3. Before deploying to production, set both `VALIDATE_ONLY = False` and `ENABLE_DEBUG_VIEW = False` so live traffic stays out of DebugView and is never excluded by GA4's Developer Traffic filter.
4. Under **Admin > Data collection and modification > Data collection**, confirm **User Data Collection Acknowledgement** is accepted (and leave the Beta **User-provided data collection** toggle off unless needed for Google Ads).

---

## Build an AI Dashboard for Your MCP Analytics

Once your MCP events are flowing into Google Analytics 4, you can connect your GA4 property to [prototypr.ai Dashboard AI](https://www.prototypr.ai/dashboards) and generate custom MCP usage reports using natural language. Measure top tools, error rates, latency, and token metrics in just a few minutes.

📊 **Dashboard AI Walkthrough:** [How to Build a Google Analytics Dashboard with AI](https://www.prototypr.ai/docs/guides/how-to-build-a-google-analytics-dashboard-with-ai)

---

## Privacy by Design

This library intentionally keeps telemetry minimal:

- Does **not** send IP addresses or `ip_override`
- Does **not** send geographic location overrides (`user_location`)
- Does **not** store or read browser cookies
- Does **not** transmit raw user prompts or LLM outputs

Always ensure any `user_id` or `error_msg` you pass is strictly non-PII in accordance with Google Analytics Terms of Service.

---

## License & Author

Released under the **MIT License**. Created by [Gareth Cull](https://www.linkedin.com/in/garethcull) at [prototypr.ai](https://www.prototypr.ai). Contributions, issues, and PRs are welcome!
