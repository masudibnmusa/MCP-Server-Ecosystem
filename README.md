# MCP Server Ecosystem

Custom **Model Context Protocol (MCP)** servers that expose your own systems (a database, a calendar, internal tools) in a standard way, plus a **client agent** that discovers those servers' capabilities at runtime and composes them to complete multi-step tasks.

> Adding a new capability means adding a server, not changing the agent.

---

## Overview

[MCP](https://modelcontextprotocol.io) is an open protocol that standardizes how LLM applications connect to tools and data. Any MCP-compatible client can use an MCP server without custom integration code.

This project has two halves:

1. **Servers** — each wraps one system and exposes:
   - **Tools**: actions the LLM can invoke (e.g. `run_query`, `create_event`)
   - **Resources**: read-only data (e.g. database schema, working hours)
   - **Prompts**: reusable workflow templates (e.g. "Analyze table X")
2. **Agent** — connects to several servers, lists their capabilities, hands the tool definitions to Claude, and routes each tool call to the server that owns it.

**Example request**

```
"Find my top 3 customers by revenue, book a review meeting with each,
 and open a ticket to track the follow-up."
```

The agent plans across servers: query the database, find free calendar slots, create events, and create a ticket, pausing for your approval before anything that writes.

---

## Features

- **Three focused MCP servers**: database, calendar, internal tools
- **Dynamic discovery**: the agent follows capability pages and refreshes its cache when servers announce changes
- **Namespaced tools** (e.g. `calendar__create_event`) to avoid collisions
- **Two transports**: stdio for local servers, streamable HTTP for remote/shared ones
- **Planner**: drafts a cross-server plan, executes step by step, re-plans on failure
- **Approval gate**: servers *declare* tool annotations (`readOnlyHint`, `destructiveHint`); the agent *enforces* approval
- **Defense in depth for SQL**: read-only connection, `sqlglot` AST validation, row limits, timeouts
- **Prompt-injection hygiene**: tool results are treated as untrusted data
- **Graceful degradation**: health checks, reconnects with backoff, and fallback behavior when a server is down
- **Call tracing**: tool calls logged with server, status, timing, and approval decision
- **Declarative registry**: add or remove servers via `registry/servers.json`, no code changes

---

## Architecture

```mermaid
flowchart TD
    U([User request]) --> P["<b>planner.py</b><br/>drafts a cross-server plan"]
    P --> L["<b>agent_loop.py</b><br/>Claude sees filtered tools from all servers<br/>(tool_selector.py)"]
    L --> G{"<b>approval_gate.py</b><br/>pauses on write/destructive tools<br/>(reads server annotations)"}
    G --> R["<b>tool_router.py</b><br/>namespaced tool name → owning server"]

    subgraph S [MCP servers]
        direction LR
        DB[("<b>database_server</b><br/>stdio")]
        CAL["<b>calendar_server</b><br/>stdio"]
        IT["<b>internal_tools_server</b><br/>streamable HTTP"]
    end

    R --> DB
    R --> CAL
    R --> IT
    DB --> IG
    CAL --> IG
    IT --> IG

    IG["<b>injection_guard.py</b><br/>wraps results as untrusted data"] --> F(["Claude → final response<br/>+ call_logger.py trace"])
```

### Example flow

| Step | Tool | Type | Approval |
|---|---|---|---|
| 1 | `database__run_query` | read-only | automatic |
| 2 | `calendar__find_free_slots` | read-only | automatic |
| 3 | `calendar__create_event` | write | **required** |
| 4 | `tickets__create_ticket` | write | **required** |

---

## Project Structure

```
MCP-Server-Ecosystem/
├── agent/                 # CLI, MCP client, planning, approvals, and traces
├── data/                  # Demo seeder and generated data files
├── registry/              # Server definitions, schema, and loader
├── security/              # Registry permissions, credentials, and result handling
├── servers/
│   ├── calendar_server/   # Local iCalendar and Google Calendar providers
│   ├── database_server/   # SQLite tools, schema resources, and query validation
│   ├── internal_tools_server/  # Demo tickets, wiki search, and chat outbox
│   ├── shared/            # Tool annotations, schemas, and errors
│   └── transport/         # Stdio, streamable HTTP, and bearer authentication
├── tests/                 # Regression tests
├── .env.example
├── requirements.txt
└── run.sh
```

---

## Getting Started

### Prerequisites

- Python 3.10+
- An Anthropic API key
- Node.js (optional, only needed for MCP Inspector)

### Installation

```bash
git clone https://github.com/masudibnmusa/MCP-Server-Ecosystem.git
cd MCP-Server-Ecosystem

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

pip install -r requirements.txt
```

### Environment setup

```bash
cp .env.example .env
```

Set `ANTHROPIC_API_KEY` and generate a private `HTTP_SERVER_TOKEN` before running the demo.
Generate a token with `python -c "import secrets; print(secrets.token_urlsafe(32))"`.

### Seed the demo data

```bash
python -m data.seed              # creates data/sample_db/demo.sqlite
```

Seeding creates missing demo files and preserves existing data. The calendar server uses `data/sample_calendar.ics` by default, so no OAuth setup is needed to get started.

---

## Configuration

### `.env`

| Variable | Description | Example |
|---|---|---|
| `ANTHROPIC_API_KEY` | API key for Claude | `sk-ant-...` |
| `CLAUDE_MODEL` | Model used by the agent | `claude-sonnet-5-5` |
| `DB_PATH` | SQLite database path | `data/sample_db/demo.sqlite` |
| `CALENDAR_PROVIDER` | `ics` or `google` | `ics` |
| `ICS_PATH` | Local calendar file | `data/sample_calendar.ics` |
| `HTTP_SERVER_TOKEN` | Bearer token for remote servers | Generated private token |
| `LOG_DIR` | Where call traces are written | `data/logs` |

Never commit `.env`. Credentials are loaded through `security/secrets_manager.py`.

### `registry/servers.json`

Servers are declared, not hardcoded:

```json
{
  "servers": [
    {
      "name": "database",
      "transport": "stdio",
      "command": "python",
      "args": ["-m", "servers.database_server.server"],
      "permissions": {
        "allow": ["run_query", "describe_table", "list_tables"],
        "deny": ["insert_record"]
      }
    },
    {
      "name": "calendar",
      "transport": "stdio",
      "command": "python",
      "args": ["-m", "servers.calendar_server.server"]
    },
    {
      "name": "tickets",
      "transport": "http",
      "url": "http://localhost:8080/mcp",
      "auth": { "type": "bearer", "env": "HTTP_SERVER_TOKEN" }
    }
  ]
}
```

To add a capability, add an entry here and restart the agent. The registry is validated against `registry/servers.schema.json`.

---

## Running

### Start the agent

```bash
./run.sh
```

The launcher seeds missing demo files and starts the internal tools HTTP server. The agent starts the stdio servers and connects to the HTTP endpoints in the registry. To manage the HTTP server separately, start it as shown below, then run `python -m agent.main`.

### Start the HTTP server (if used)

```bash
python -m servers.transport.http_runner --server internal_tools --port 8080
```

### Run a one-shot demo

```bash
./run.sh "Find my top 3 customers by revenue, book a review meeting with each, and create a follow-up ticket."
```

### Example session

```
> Find my top 3 customers by revenue, book a review meeting with each, and create a follow-up ticket

Plan:
  1. Query top 3 customers by revenue          (database)
  2. Find free 30-min slots this week          (calendar)
  3. Create 3 review events                    (calendar)  needs approval
  4. Create a follow-up ticket                 (tickets)   needs approval

[approval] calendar__create_event
  title: "Acme Corp: Account Review"
  time:  Tue 14:00-14:30
  Approve? [y/N/a(ll)]
```

---

## Server Catalog

### Database server

| Kind | Name | Notes |
|---|---|---|
| Tool | `run_query` | Read-only; AST-validated; row limit and timeout enforced |
| Tool | `describe_table` | Columns and types |
| Tool | `list_tables` | |
| Tool | `insert_record` | **Write**; annotated destructive; requires approval |
| Resource | `schema://main` | Full schema |
| Resource | `sample://{table}` | Sample rows |
| Prompt | `analyze_table` | "Analyze table X" template |

### Calendar server

| Kind | Name | Notes |
|---|---|---|
| Tool | `list_events` | Read-only |
| Tool | `find_free_slots` | Read-only |
| Tool | `create_event` | **Write**; requires approval |
| Resource | `calendar://working-hours` | |
| Resource | `calendar://list` | |
| Prompt | `schedule_review_meeting` | |

### Internal tools server

| Kind | Name | Notes |
|---|---|---|
| Tool | `create_ticket` | **Write**; requires approval |
| Tool | `search_wiki` | Read-only |
| Tool | `post_to_chat` | **Write**; requires approval |
| Resource | `tickets://templates` | |
| Resource | `team://members` | |

---

## How the Agent Works

1. **Connect**: `connection_manager.py` starts or connects to each server in the registry, with reconnect and backoff.
2. **Discover**: `capability_loader.py` lists tools, resources, and prompts from every server.
3. **Namespace**: `namespace.py` prefixes each tool with its server name (`calendar__create_event`). It splits on the **first** `__` only and validates names against LLM tool-name rules.
4. **Select**: `tool_selector.py` filters the tool list per task to keep the context small.
5. **Plan**: `planner.py` drafts a cross-server plan, then executes it step by step and re-plans on failure.
6. **Gate**: `approval_gate.py` checks each tool's annotations and pauses for your OK on write or destructive calls.
7. **Route**: `tool_router.py` sends the call to the owning server.
8. **Sanitize**: `injection_guard.py` marks results as untrusted data before they reach the model.
9. **Log**: `call_logger.py` records the call.
10. **Degrade gracefully**: if a server is down, `degradation.py` decides whether to skip, retry, or tell you.

---

## Security Model

| Layer | Protection |
|---|---|
| **SQL safety** | SQLite opened with `mode=ro`; `sqlglot` parses queries and rejects non-`SELECT` statements, multi-statement input, and unsafe constructs; row limits and timeouts at the connection level |
| **Write isolation** | `insert_record` lives in `write_tools.py` with a separate read-write connection and a destructive annotation |
| **Single source of truth for approvals** | Servers declare `readOnlyHint` / `destructiveHint` / `idempotentHint`; only `approval_gate.py` enforces |
| **Permissions** | Per-server, per-tool allow/deny rules in `security/permissions.py` |
| **Secrets** | Loaded from the environment or local `.env` |
| **Prompt injection** | Tool results are treated as untrusted data and never as instructions |
| **Remote servers** | Bearer-token validation in `servers/transport/http_auth.py` |

> Treat annotations from servers you don't control as hints, not guarantees. Only trust them for servers you operate.

---

## Conversation history

The agent keeps excerpts from the six most recent turns and up to 24 recent action records in memory for the current session. It trims older tool exchanges during long tasks while keeping each call paired with its result. The newest exchange stays intact when it exceeds the working history budget. Operation IDs can be used to check unconfirmed writes even after the conversation ends.

## Retrying writes

Ticket creation, chat queueing, and calendar event creation accept an optional `operation_id` containing 32 lowercase hexadecimal characters. The agent supplies one when it calls these tools. Keep the same ID and arguments when retrying a write after a timeout. Use the same server's `get_operation_status` tool with the ID and original tool name to check whether the write was recorded. A missing record means the write has yet to be observed.

## Observability

Every tool call is written to `data/logs/` with:

- Timestamp
- Namespaced tool name and owning server
- Success or error status
- Latency
- Approval decision (auto, approved, denied)

Trace files contain execution metadata. Tool arguments, result bodies, and plan text stay out of traces.

View a trace:

```bash
python -m agent.observability.trace_viewer data/logs/<session>.jsonl
```

---

## Testing

```bash
python -m pytest
```

The regression tests cover approval display, tool metadata changes, CLI errors, private traces, HTTP token validation, calendar availability and concurrent ICS writes, SQLite discovery and binary output, and repeatable demo seeding. They use temporary files and mocked external services.

GitHub Actions also runs the MCP transport smoke test. Run it locally with `RUN_MCP_SMOKE=1 python -m pytest` to exercise subprocesses and a loopback HTTP server.

---

## Debugging with MCP Inspector

Test any server in isolation, without the agent:

```bash
npx @modelcontextprotocol/inspector python -m servers.database_server.server
```

---

## Troubleshooting

| Problem | Likely cause / fix |
|---|---|
| `Tool name invalid` from the API | Tool names must match `^[a-zA-Z0-9_-]{1,64}$`. Check `namespace.py` output. |
| Server shows as down | Run it alone with the Inspector and check stderr. Stdio servers must never print to stdout. |
| `attempt to write a readonly database` | Expected for `run_query`. Use `insert_record` (requires approval). |
| HTTP server returns 401 | `HTTP_SERVER_TOKEN` mismatch between server and registry entry. |
| Agent picks the wrong tool | Improve the tool's name, description, and input schema; the LLM selects by these. |
| Too many tools in context | Tune `tool_selector.py` or narrow the registry. |

---

## Contributing

1. Fork the repo and create a feature branch
2. Add or update tests
3. Run `python -m pytest`
4. Open a pull request describing the change

To add a new server: create it under `servers/`, annotate every tool, document it in the Server Catalog above, and add it to `registry/servers.json`.

---

## License

Released under the [MIT License](LICENSE).