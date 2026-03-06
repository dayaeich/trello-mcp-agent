# Trello MCP Server + ADK Agent (Backend-Only, GCP, Multi‑Tenant)

**Backend-only** setup to control Trello via natural language:
- **MCP server (Python/Starlette)** exposing Trello tools (OAuth 1.0a) and persisting per‑tenant tokens in Firestore.
- **ADK agent (Gemini)** that connects to the MCP over **Streamable HTTP** and acts autonomously (tool‑first, language mirroring).
- **No UI included** — intended to be consumed by your own frontend or orchestration layer.

> Project defaults used below:
>
> - GCP Project: `**********`
> - Region: `us-central1`
> - MCP Service: `trello-mcp`
> - Agent Service (headless): `trello-agent`
> - Example MCP base URL (from your deploy): `https://trello-mcp-********.us-central1.run.app` (endpoint = `/mcp`)
>
> You can rename services; just update variables accordingly.

---

## Architecture

```
Front‑end / Client ──(SSE to /mcp)──> ADK Agent (Gemini)
                                 │
                                 └─(Streamable HTTP / MCP)──> MCP Server ──> Trello API
                                                                │
                                                                └── Firestore (per‑tenant tokens)
```

- **Multi‑tenant:** tokens are stored by `tenant_id` (email/org id) in Firestore by the MCP server.
- **No .env in production:** secrets come from **Secret Manager** and are injected at deploy time.
- **OAuth:** Trello OAuth 1.0a with callback hosted by the MCP server.
- **Security:** Optionally lock MCP with a bearer token; the agent sends `Authorization: Bearer ...` automatically if set.

---

## Repository Layout (recommended)

```
trello-mcp-server-agent/
├─ mcp-server/
│  ├─ Dockerfile
│  ├─ requirements.txt         # use the generated mcp-server-requirements.txt 
│  ├─ main.py                  # Streamable HTTP MCP server (Starlette)
│  ├─ storage.py               # Firestore persistence for per‑tenant tokens
│  └─ trello_client.py         # Thin Trello REST client (OAuth1 session)
├─ agent/
│  ├─ adk_trello_agent/
│  │  ├─ __init__.py
│  │  └─ agent.py              # ADK agent (tool‑first, autonomous, 
├─ README.md
└─ .gitignore                  # optional; keep secrets out of git
```

> You already have working code. Keep your current Python files; just ensure the directory layout matches your deploy commands.

---

## Prerequisites

- **GCP project** with billing enabled.
- **Cloud SDK (`gcloud`)** — use Cloud Shell for convenience.
- **Trello** Consumer Key/Secret (create an app / Power‑Up).
- **Google AI Studio** API key (for Gemini) — or switch to Vertex later.
- Add your **MCP base URL origin** (scheme + host, no path) as **Allowed Origin** in Trello App settings.

---

## Backend‑Only Deployment (Cloud Shell — copy & paste)

> All steps are idempotent. If a resource exists, creating a new version or no‑op is fine.

### 0) Variables

```bash
PROJECT=**********
REGION=us-central1*
MCP_SERVICE=trello-mcp
AGENT_SERVICE=trello-agent

gcloud config set project $PROJECT
```

### 1) Enable APIs & Firestore

```bash
gcloud services enable run.googleapis.com secretmanager.googleapis.com firestore.googleapis.com cloudbuild.googleapis.com
gcloud firestore databases create --location=$REGION || true
```

### 2) Secrets (create or add versions)

```bash
# Trello app keys
echo -n "YOUR_TRELLO_CONSUMER_KEY"    | gcloud secrets create TRELLO_CONSUMER_KEY    --data-file=- || echo -n "YOUR_TRELLO_CONSUMER_KEY"    | gcloud secrets versions add TRELLO_CONSUMER_KEY --data-file=-

echo -n "YOUR_TRELLO_CONSUMER_SECRET" | gcloud secrets create TRELLO_CONSUMER_SECRET --data-file=- || echo -n "YOUR_TRELLO_CONSUMER_SECRET" | gcloud secrets versions add TRELLO_CONSUMER_SECRET --data-file=-

# Gemini (Google AI Studio) API key for the agent
echo -n "YOUR_GOOGLE_AI_STUDIO_API_KEY" | gcloud secrets create GOOGLE_API_KEY --data-file=- || echo -n "YOUR_GOOGLE_AI_STUDIO_API_KEY" | gcloud secrets versions add GOOGLE_API_KEY --data-file=-
```

### 3) IAM for Cloud Run default service account

```bash
PROJECT_NUMBER=$(gcloud projects describe $PROJECT --format='value(projectNumber)')
SA="$PROJECT_NUMBER-compute@developer.gserviceaccount.com"

gcloud projects add-iam-policy-binding $PROJECT   --member="serviceAccount:$SA"   --role="roles/secretmanager.secretAccessor"

gcloud projects add-iam-policy-binding $PROJECT   --member="serviceAccount:$SA"   --role="roles/datastore.user"
```

### 4) Build & Deploy MCP Server

```bash
cd mcp-server
# build
gcloud builds submit --tag gcr.io/$PROJECT/$MCP_SERVICE
# deploy
gcloud run deploy $MCP_SERVICE   --image gcr.io/$PROJECT/$MCP_SERVICE   --region $REGION   --allow-unauthenticated   --set-secrets TRELLO_CONSUMER_KEY=TRELLO_CONSUMER_KEY:latest,TRELLO_CONSUMER_SECRET=TRELLO_CONSUMER_SECRET:latest   --set-env-vars TRELLO_APP_NAME="ADK Trello MCP"

# get URL and remember to add its ORIGIN to Trello Allowed Origins
MCP_URL=$(gcloud run services describe $MCP_SERVICE --region $REGION --format='value(status.url)')
echo "MCP base URL: $MCP_URL"
echo "MCP endpoint: $MCP_URL/mcp"
```

**Add this exact origin (no path) to Trello Allowed Origins:**

```
$MCP_URL
```

Example with your current deployment:
```
https://trello-mcp-**********.us-central1.run.app
```

MCP endpoints:
- `GET /` → health (“OK”)
- `POST /mcp` → Streamable HTTP (MCP)
- `GET /oauth/callback` and `GET /mcp/oauth/callback` → OAuth return (both are handled)

### 5) Build & Deploy **Headless ADK Agent**

The ADK CLI deploys a headless service that exposes **`/mcp`** for SSE streaming.

```bash
cd ../agent

# Ensure the ADK CLI is available (install once if missing)
adk --help | head -n 1 || pip install google-adk

# Deploy (Cloud Run)
adk deploy cloud_run   --project=$PROJECT   --region=$REGION   --service_name=$AGENT_SERVICE   .

# Inject environment and secrets
gcloud run services update $AGENT_SERVICE   --region $REGION   --set-env-vars MCP_URL=$MCP_URL/mcp   --set-env-vars GOOGLE_GENAI_USE_VERTEXAI=FALSE   --set-secrets GOOGLE_API_KEY=GOOGLE_API_KEY:latest
```

**Public access (optional):**

```bash
gcloud run services add-iam-policy-binding $AGENT_SERVICE   --region $REGION   --member="allUsers"   --role="roles/run.invoker"
```

Get the URL:

```bash
AGENT_URL=$(gcloud run services describe $AGENT_SERVICE --region $REGION --format='value(status.url)')
echo "Agent base URL: $AGENT_URL"
echo "Agent /mcp endpoint (SSE): $AGENT_URL/mcp"
```

> Your frontend should POST to `AGENT_URL/mcp` with `Accept: text/event-stream` and stream the response.

---

## Front‑End Integration Notes (Backend‑Only)

The headless agent exposes **`/mcp`** which streams **Server‑Sent Events (SSE)**.

**Client expectations:**
- `POST` with headers:
  - `Content-Type: application/json`
  - `Accept: text/event-stream`
- Stream the response body and render incremental events.
- First user message should include or lead the agent to collect a `tenant_id`.
- The agent will call `trello.ensure_auth` (with `callback_base_url` = MCP base) and return an **authorization URL** if needed, then proceed with Trello operations.

> The MCP wire payload is handled by the ADK runtime; your client’s responsibility is to stream SSE from `/mcp` and render messages. If you build a bespoke client, ensure it supports streaming (`fetch` with `ReadableStream`, or EventSource‑like consumption).

---

## Requirements

Use these **requirements.txt** as a baseline (pin/lock as you prefer).

- `mcp-server/requirements.txt` → see `mcp-server-requirements.txt` attached to this message
- `agent/requirements.txt` → see `agent-requirements.txt` attached to this message

---

## Troubleshooting

- **Trello “Invalid return_url”** → Trello app **Allowed Origins** must contain the **exact origin** of your MCP base URL (scheme + host, no path).
- **Callback hits `/mcp/oauth/callback`** → The server handles both `/oauth/callback` and `/mcp/oauth/callback`.
- **Model complains about Vertex** → Set `GOOGLE_GENAI_USE_VERTEXAI=FALSE` and provide `GOOGLE_API_KEY`.
- **Secret access denied** → Grant `roles/secretmanager.secretAccessor` to the Cloud Run service account.
- **Firestore permission issues** → Grant `roles/datastore.user` to the same account.
- **No MCP logs** → Ensure the agent is configured with **Streamable HTTP** and the endpoint points to `MCP_URL/mcp`.

Logs & health:

```bash
gcloud run logs read $MCP_SERVICE   --region $REGION --limit=100
gcloud run logs read $AGENT_SERVICE --region $REGION --limit=100

curl -s $MCP_URL/
```

---


