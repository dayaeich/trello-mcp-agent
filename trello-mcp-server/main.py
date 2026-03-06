import os
import json
import logging
import contextlib
from typing import Any, AsyncIterator

from starlette.applications import Starlette
from starlette.routing import Mount, Route
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse

import mcp.types as types
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager

from requests_oauthlib import OAuth1Session

import os, json, logging, contextlib
from urllib.parse import urlparse
from starlette.applications import Starlette
from starlette.routing import Mount, Route
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse

import mcp.types as types
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from requests_oauthlib import OAuth1Session

from storage import save_request_token, save_access_tokens, get_tokens, is_authorized
from trello_client import TrelloClient

APP_NAME = os.getenv("TRELLO_APP_NAME", "ADK Trello MCP")
CONSUMER_KEY = os.environ["TRELLO_CONSUMER_KEY"]
CONSUMER_SECRET = os.environ["TRELLO_CONSUMER_SECRET"]

REQ_TOKEN_URL = "https://trello.com/1/OAuthGetRequestToken"
AUTH_URL      = "https://trello.com/1/OAuthAuthorizeToken"
ACCESS_URL    = "https://trello.com/1/OAuthGetAccessToken"

logger = logging.getLogger("trello-mcp")
logging.basicConfig(level=logging.INFO)

app = Server("trello-mcp")

def _tool_schema(name: str, description: str, props: dict, required: list[str]):
    return types.Tool(
        name=name,
        description=description,
        inputSchema={"type":"object","properties":props,"required":required}
    )

def _origin_of(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}"

@app.list_tools()
async def list_tools() -> list[types.Tool]:
    return [
        _tool_schema(
            "trello.ensure_auth",
            "Ensure Trello auth for a tenant. Returns status and an auth URL when needed.",
            {
                "tenant_id": {"type":"string","description":"Tenant identifier (organization/user)"},
                "callback_base_url": {"type":"string","description":"Public base URL of this service (e.g. https://your-service.run.app) for OAuth callback"}
            },
            ["tenant_id","callback_base_url"]
        ),
        _tool_schema("trello.list_boards","List boards for the authorized user.",
                     {"tenant_id":{"type":"string"}},["tenant_id"]),
        _tool_schema("trello.list_lists","List lists in a board.",
                     {"tenant_id":{"type":"string"},"board_id":{"type":"string"}},["tenant_id","board_id"]),
        _tool_schema("trello.list_cards","List cards in a list.",
                     {"tenant_id":{"type":"string"},"list_id":{"type":"string"}},["tenant_id","list_id"]),
        _tool_schema("trello.create_card","Create a card in the given list.",
                     {"tenant_id":{"type":"string"},"list_id":{"type":"string"},"name":{"type":"string"},
                      "desc":{"type":"string"},"due":{"type":"string"},"labels":{"type":"string"}},["tenant_id","list_id","name"]),
        _tool_schema("trello.move_card","Move a card to a different list.",
                     {"tenant_id":{"type":"string"},"card_id":{"type":"string"},"new_list_id":{"type":"string"}},
                     ["tenant_id","card_id","new_list_id"]),
        _tool_schema("trello.update_card","Update card fields (name/desc/due).",
                     {"tenant_id":{"type":"string"},"card_id":{"type":"string"},"name":{"type":"string"},
                      "desc":{"type":"string"},"due":{"type":"string"}},["tenant_id","card_id"]),
        _tool_schema("trello.delete_card","Delete a card.",
                     {"tenant_id":{"type":"string"},"card_id":{"type":"string"}},["tenant_id","card_id"]),
        _tool_schema("trello.add_comment","Add a comment to a card.",
                     {"tenant_id":{"type":"string"},"card_id":{"type":"string"},"text":{"type":"string"}},
                     ["tenant_id","card_id","text"])
    ]

def _client_for(tenant_id: str) -> TrelloClient:
    tokens = get_tokens(tenant_id)
    if not (tokens and tokens.get("access_token") and tokens.get("access_token_secret")):
        raise RuntimeError("Tenant is not authorized. Call trello.ensure_auth first.")
    return TrelloClient(
        consumer_key=CONSUMER_KEY,
        consumer_secret=CONSUMER_SECRET,
        access_token=tokens["access_token"],
        access_token_secret=tokens["access_token_secret"],
    )

@app.call_tool()
async def call_tool(name: str, arguments: dict) -> list[types.Content]:
    try:
        if name == "trello.ensure_auth":
            tenant_id = arguments["tenant_id"]
            callback_base = arguments["callback_base_url"].rstrip("/")
            callback_url = f"{callback_base}/oauth/callback?tenant_id={tenant_id}"

            if is_authorized(tenant_id):
                return [types.TextContent(type="text", text=json.dumps({"status":"authorized"}))]

            oauth = OAuth1Session(client_key=CONSUMER_KEY, client_secret=CONSUMER_SECRET, callback_uri=callback_url)
            fetch_resp = oauth.fetch_request_token(REQ_TOKEN_URL)
            request_token = fetch_resp.get("oauth_token")
            request_secret = fetch_resp.get("oauth_token_secret")
            save_request_token(tenant_id, request_token, request_secret)

            return_origin = _origin_of(callback_base)
            params = {
                "oauth_token": request_token,
                "name": APP_NAME,
                "scope": "read,write",
                "expiration": "never",
                "return_url": return_origin,
            }
            authorize_url = oauth.authorization_url(AUTH_URL, **params)
            return [types.TextContent(type="text", text=json.dumps({"status":"needs_authorization","authorize_url": authorize_url}))]

        tenant_id = arguments["tenant_id"]
        client = _client_for(tenant_id)

        if name == "trello.list_boards":
            data = client.list_boards()
        elif name == "trello.list_lists":
            data = client.list_lists(arguments["board_id"])
        elif name == "trello.list_cards":
            data = client.list_cards(arguments["list_id"])
        elif name == "trello.create_card":
            data = client.create_card(arguments["list_id"], arguments["name"],
                                      arguments.get("desc"), arguments.get("due"), arguments.get("labels"))
        elif name == "trello.move_card":
            data = client.move_card(arguments["card_id"], arguments["new_list_id"])
        elif name == "trello.update_card":
            data = client.update_card(arguments["card_id"], arguments.get("name"),
                                      arguments.get("desc"), arguments.get("due"))
        elif name == "trello.delete_card":
            data = client.delete_card(arguments["card_id"])
        elif name == "trello.add_comment":
            data = client.add_comment(arguments["card_id"], arguments["text"])
        else:
            raise ValueError(f"Unknown tool: {name}")

        return [types.TextContent(type="text", text=json.dumps(data))]
    except Exception as e:
        logger.exception("Tool call failed")
        return [types.TextContent(type="text", text=json.dumps({"error": str(e)}))]

# --- OAuth callback handler (used by both /oauth/callback and /mcp/oauth/callback) ---
async def oauth_callback(request: Request):
    tenant_id = request.query_params.get("tenant_id")
    oauth_token = request.query_params.get("oauth_token")
    oauth_verifier = request.query_params.get("oauth_verifier")
    if not (tenant_id and oauth_token and oauth_verifier):
        return JSONResponse({"error":"Missing parameters"}, status_code=400)

    tokens = get_tokens(tenant_id)
    if not tokens or tokens.get("request_token") != oauth_token:
        return JSONResponse({"error":"Invalid or expired request token"}, status_code=400)

    oauth = OAuth1Session(
        client_key=CONSUMER_KEY,
        client_secret=CONSUMER_SECRET,
        resource_owner_key=tokens["request_token"],
        resource_owner_secret=tokens["request_token_secret"],
        verifier=oauth_verifier
    )
    access = oauth.fetch_access_token(ACCESS_URL)
    access_token = access.get("oauth_token")
    access_secret = access.get("oauth_token_secret")
    save_access_tokens(tenant_id, access_token, access_secret)
    return PlainTextResponse("Trello authorization complete. You can return to the chat.")

async def health(_):
    return PlainTextResponse("OK")

def create_starlette_app():
    session_manager = StreamableHTTPSessionManager(app=app, event_store=None, json_response=False, stateless=True)

    async def handle_mcp(scope, receive, send):
        await session_manager.handle_request(scope, receive, send)

    @contextlib.asynccontextmanager
    async def lifespan(_):
        async with session_manager.run():
            yield

    # IMPORTANT: callback routes FIRST, then Mount("/mcp", ...)
    return Starlette(
        debug=False,
        routes=[
            Route("/oauth/callback", endpoint=oauth_callback, methods=["GET"]),
            Route("/mcp/oauth/callback", endpoint=oauth_callback, methods=["GET"]),  # fallback for bad bases
            Mount("/mcp", app=handle_mcp),
            Route("/", endpoint=health, methods=["GET"]),
        ],
        lifespan=lifespan
    )

starlette_app = create_starlette_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(starlette_app, host="0.0.0.0", port=int(os.getenv("PORT", "8080")))
        lifespan=lifespan
    )

starlette_app = create_starlette_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(starlette_app, host="0.0.0.0", port=int(os.getenv("PORT", "8080")))

