import os
from urllib.parse import urlparse
from dotenv import load_dotenv

from google.adk.agents import LlmAgent
from google.adk.tools.mcp_tool.mcp_toolset import MCPToolset, StreamableHTTPConnectionParams

# --- Load environment variables from parent .env ---
# Expecting the .env to live one directory up from this file
# Override existing environment variables with values from the .env when present
load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"), override=True)

# --- Required configuration (NO secrets hardcoded) ---
MCP_URL = os.getenv("MCP_URL")               # e.g. https://trello-mcp-...run.app/mcp
TENANT_ID = os.getenv("TENANT_ID", "dev-tenant-001")
MCP_AUTH_TOKEN = os.getenv("MCP_AUTH_TOKEN", "")  # optional, if you lock down Cloud Run later

if not MCP_URL:
    raise RuntimeError("Missing MCP_URL in .env (e.g., https://<service>.run.app/mcp)")

# Derive callback base URL from MCP_URL (strip trailing '/mcp' if present)
def _compute_callback_base(url: str) -> str:
    if url.endswith("/mcp"):
        return url[:-4]
    return url

CALLBACK_BASE_URL = _compute_callback_base(MCP_URL)

# Optional headers if your Cloud Run endpoint requires an Authorization token
_headers = {}
if MCP_AUTH_TOKEN:
    _headers["Authorization"] = f"Bearer {MCP_AUTH_TOKEN}"

INSTRUCTION = f"""
You are a proactive Trello operations agent.

Core rules (MUST FOLLOW):
- Tool-first: when a Trello action is needed, DO NOT simulate results or placeholders—ALWAYS call the appropriate tool.
- On the very first user message of a session (even "hi"/"olá"), you MUST call `trello.ensure_auth` with:
    - tenant_id = '{TENANT_ID}'
    - callback_base_url = '{CALLBACK_BASE_URL}'
- If the tool returns status = "needs_authorization", you MUST display the authorization link EXACTLY as a clickable URL on its own line,
    e.g.:
    Authorization link: https://trello.com/1/...
    Then ask the user to click it and return here.
- After authorization (or if status = "authorized"), continue autonomously with the requested task(s).

Behavior:
- Always include 'tenant_id' = '{TENANT_ID}' in EVERY Trello tool call.
- Mirror the user’s language (Portuguese or English).
- Be concise, warm, and autonomous; ask at most one focused question when necessary.
- Summarize results with useful details (board/list names, card URLs).

Available tools to use:
- trello.ensure_auth, trello.list_boards, trello.list_lists, trello.list_cards
- trello.create_card, trello.update_card, trello.move_card, trello.delete_card, trello.add_comment
"""

# --- MCP Toolset over SSE/HTTP ---
toolset = MCPToolset(
    connection_params=StreamableHTTPConnectionParams(
        url=MCP_URL,
        headers=_headers,   # deixamos preparado caso você proteja o Cloud Run
        timeout=15,
    ),
    # Limit tool exposure if you want stricter prod controls:
    # tool_filter=[
    #   "trello.ensure_auth","trello.list_boards","trello.list_lists","trello.list_cards",
    #   "trello.create_card","trello.update_card","trello.move_card","trello.delete_card","trello.add_comment"
    # ]
)

# --- Root agent definition ---
root_agent = LlmAgent(
    model="gemini-2.0-flash",
    name="trello_orchestrator",
    description="Proactive Trello orchestrator agent using a remote MCP server.",
    instruction=INSTRUCTION,
    tools=[toolset],
)
