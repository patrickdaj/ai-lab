# AI Lab

Local AI infrastructure for the security curriculum, using Meridian Financial Services as a fictional lab environment.
Two services in Docker, one vector store, one MCP server, four tools — all running
on your machine with no external API calls required.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│  Clients                                                    │
│  Claude Code · Claude Desktop · Continue (VS Code)         │
│  Ollama Python bridge (demo.py)                            │
└────────────────────┬────────────────────────────────────────┘
                     │ MCP over SSE  http://localhost:8001/sse
                     ▼
         ┌───────────────────────┐
         │  mcp-firewall         │  Docker (port 8001)
         │  FastMCP + server.py  │
         │  4 tools ─────────────┼──► list_firewall_configs
         │                       │    parse_firewall_config
         │                       │    diff_configs
         │                       │    search_firewall_rules ──┐
         └──────────┬────────────┘                           │ embed + query
                    │ bind mount (read-only)                 ▼
         data/firewall-configs/   ◄───────────  ChromaDB  ──────────
         9 PAN-OS configs              Docker (port 8000)
         fictional lab env             99 rule vectors
                                       nomic-embed-text
```

---

## Prerequisites

| Requirement | Notes |
|-------------|-------|
| Docker Desktop | Both services run as containers |
| Ollama | `brew install ollama` — runs on the host |
| `nomic-embed-text` | `ollama pull nomic-embed-text` — embedding model |
| A chat model | `ollama pull llama3.1:8b` recommended |
| uv | `brew install uv` — Python package runner |

---

## Quick start

```bash
cd projects/ai-lab

# 1. Start services
docker compose up -d

# 2. Seed ChromaDB (one-time, ~15s — required for search_firewall_rules)
uv run python rag/seed_rag.py

# 3. Verify tools are reachable
uv run python mcp_firewall/demo.py --question "List the available firewall configs."
```

To re-seed after changing configs:
```bash
uv run python rag/seed_rag.py --reset
```

To rebuild the MCP server after editing `server.py`:
```bash
docker compose build mcp-firewall && docker compose up -d mcp-firewall
```

---

## Connecting clients

All clients hit the same SSE endpoint: **`http://localhost:8001/sse`**

### Claude Code

```bash
# Add (one-time, project-scoped)
claude mcp add firewall-mcp --transport sse http://localhost:8001/sse

# Verify
claude mcp list

# Remove
claude mcp remove firewall-mcp
```

All four tools appear automatically. Claude calls them when you ask firewall
questions — no special prompt needed.

---

### Claude Desktop

Claude Desktop only accepts stdio-transport MCP servers in its config validator.
Use `mcp-remote` (a zero-install Node.js bridge) to relay stdio ↔ SSE:

Add to `~/Library/Application Support/Claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "firewall-mcp": {
      "command": "npx",
      "args": ["-y", "mcp-remote", "http://localhost:8001/sse"]
    }
  }
}
```

Requires Node.js / npx (install via `brew install node` or nvm). `mcp-remote` is
downloaded automatically on first launch. Restart Claude Desktop after editing.
Tools appear automatically.

---

### Continue (VS Code)

Continue is an open-source AI coding assistant that runs in VS Code and talks to
Ollama as its inference backend. Adding the MCP server makes all four tools
available to your local model — no Anthropic products in the loop.

**Install:** VS Code Extensions → search "Continue" → install.

**Add the MCP server** — save this as `.continue/mcpServers/firewall-mcp.yaml`:

```yaml
name: firewall-mcp
version: 0.0.1
schema: v1
mcpServers:
  - name: firewall-mcp
    url: http://localhost:8001/sse
    type: sse
```

`url` and `type` must be flat properties on the server object — do **not** nest
them under a `transport:` key (Continue's schema validator will silently skip the
server if you do).

**Add agent-capable models** in `~/.continue/config.yaml`:

```yaml
models:
  - name: Mistral Nemo (Agent)
    provider: openai
    model: mistral-nemo
    apiBase: http://localhost:11434/v1
    apiKey: ollama
    roles:
      - chat

  - name: Llama 3.1 8B (Agent)
    provider: openai
    model: llama3.1:8b
    apiBase: http://localhost:11434/v1
    apiKey: ollama
    roles:
      - chat
```

Route agent models through `provider: openai` pointed at Ollama's OpenAI-compatible
endpoint (`localhost:11434/v1`). Continue's native Ollama provider has a separate
tool-call code path that is less reliable — the OpenAI-compatible path correctly
sends `tools:` arrays and parses `tool_calls` response objects.

Pull the recommended models:
```bash
ollama pull mistral-nemo   # ~7 GB — best local tool-calling reliability
ollama pull llama3.1:8b    # ~5 GB — fallback
```

In Continue: switch to **Agent** mode and select **Mistral Nemo (Agent)** from
the model picker. Reload VS Code after editing the YAML files.

This is the "not Claude-locked" proof from week 1 — same MCP server, different
client, local model only.

---

### Ollama Python bridge

Ollama doesn't speak MCP natively. `mcp_firewall/demo.py` bridges them: it
connects to the MCP server with the Python SDK, translates tools to Ollama format,
and runs an agentic tool-calling loop.

```bash
uv run python mcp_firewall/demo.py                          # built-in demo questions
uv run python mcp_firewall/demo.py --model qwen2.5-coder:7b
uv run python mcp_firewall/demo.py --question "your question"
```

---

## RAG standalone chat

The `rag/rag_chat.py` script drives the same ChromaDB collection directly from
the command line, without going through the MCP server:

```bash
uv run python rag/rag_chat.py --question "which rules restrict PCI egress?"
uv run python rag/rag_chat.py          # interactive loop
uv run python rag/rag_chat.py --top-k 10 --model qwen2.5-coder:7b
```

Use this for experimentation. In production workflows, prefer `search_firewall_rules`
through the MCP so any client can access RAG.

---

## Component docs

| Directory | What's inside |
|-----------|---------------|
| [mcp_firewall/](mcp_firewall/README.md) | Tool reference, Ollama bridge examples, model comparison |
| [rag/](rag/README.md) | Live RAG examples, RAG vs MCP comparison, script options |
| [bench/](bench/README.md) | Benchmark results and model selection guidance |
| [data/firewall-configs/](data/firewall-configs/README.md) | The 9 PAN-OS configs, fictional Meridian Financial topology |
