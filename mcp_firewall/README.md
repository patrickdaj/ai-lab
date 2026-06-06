# MCP Firewall Analyzer

A [Model Context Protocol](https://modelcontextprotocol.io) server that exposes Palo Alto
firewall configs as structured tools any MCP-capable client can call — Claude Code,
Claude Desktop, or a local Ollama model bridged in Python.

---

## What's in here

```
mcp_firewall/
├── server.py          FastMCP server — defines the two MCP tools
├── demo.py            Ollama bridge — drives the MCP server with a local model
├── parsers/
│   └── panos.py       PAN-OS set-command parser (regex → structured dict)
├── Dockerfile         python:3.12-slim image, listens on port 8000
└── requirements.txt   fastmcp>=2.0
```

The configs the server reads are in `../data/firewall-configs/` (9 devices: 2 DC,
2 cloud, 5 branches for Meridian Financial Services — see that directory's README).

---

## Tools exposed

### `list_firewall_configs()`
Returns a sorted list of `.conf` filenames available on the server.

```json
["branch-atl-fw01.conf", "branch-dal-fw01.conf", ..., "dc-seg-fw01.conf"]
```

### `parse_firewall_config(filename)`
Parses a PAN-OS set-command config and returns a structured dict:

```json
{
  "device": "branch-atl-fw01",
  "zones": ["OUTSIDE", "TRUST", "VPN"],
  "address_objects": { "ATL-LAN": "192.168.40.0/24", ... },
  "address_groups":  { "DC-CORP-DCs": ["CORP-ADC-01", "CORP-ADC-02"], ... },
  "security_rules":  [ { "position": 1, "name": "...", "action": "allow", ... } ],
  "nat_rules":       [ { "position": 1, "name": "...", ... } ]
}
```

Rules come back in **policy order** — position 1 is the first match. Address objects
and groups are included so names can be resolved to IPs without a follow-up call.

---

## Running the server

The server is wired into `docker-compose.yml` alongside ChromaDB:

```bash
cd projects/ai-lab
docker compose up -d          # starts both mcp-firewall (8001) and chromadb (8000)
docker compose logs -f mcp-firewall   # watch startup
```

The MCP SSE endpoint is: **`http://localhost:8001/sse`**

To rebuild after changing `server.py` or `parsers/panos.py`:
```bash
docker compose build mcp-firewall && docker compose up -d mcp-firewall
```

---

## Connecting from Claude Code

This is what we use in this repo. The `claude mcp add` command registers the server
in your Claude Code config and makes it available in every session for this project.

**Add it (one-time):**
```bash
claude mcp add firewall-mcp --transport sse http://localhost:8001/sse
```

**Verify it's registered:**
```bash
claude mcp list
```

**Remove it:**
```bash
claude mcp remove firewall-mcp
```

Once added, Claude Code sees `list_firewall_configs` and `parse_firewall_config` as
native tools and calls them automatically when you ask firewall questions. The MCP
server instructions (defined in `server.py`) tell Claude to always call
`list_firewall_configs` first before `parse_firewall_config`.

---

## Connecting from Claude Desktop

Add this to `~/Library/Application Support/Claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "firewall-mcp": {
      "url": "http://localhost:8001/sse"
    }
  }
}
```

Restart Claude Desktop. The tools appear automatically in the UI.

---

## Calling via Ollama (Python bridge)

Ollama supports tool calling (OpenAI-compatible format) but doesn't speak MCP
natively. The bridge pattern: connect to the MCP server with the `mcp` Python SDK,
translate tools to Ollama format, run an agentic loop where Ollama decides which
tools to call and you execute them against the MCP server.

The `mcp` and `ollama` packages are already in `pyproject.toml`. The bridge is in
`demo.py` — run it with:

```bash
uv run python mcp_firewall/demo.py                                  # built-in questions
uv run python mcp_firewall/demo.py --model qwen2.5-coder:7b
uv run python mcp_firewall/demo.py --question "your question here"
```

### Live runs (`llama3.1:8b`)

**Listing configs** — single tool call, works cleanly:

```
Q: List the available firewall configs.

The available firewall configs are:

1. branch-atl-fw01.conf       5. branch-sea-fw01.conf
2. branch-dal-fw01.conf       6. cloud-edge-fw01.conf
3. branch-den-fw01.conf       7. cloud-seg-fw01.conf
4. branch-nyc-fw01.conf       8. dc-edge-fw01.conf
                              9. dc-seg-fw01.conf
```

**Specific factual lookup** — names the file, gets a precise answer:

```
Q: On branch-den-fw01, what destinations are the card terminals allowed to reach?

Based on the firewall configuration, the card terminals (DEN-CardTerminals) are
allowed to reach the following destinations:

* PCI-CardProcessor-01 (10.10.40.10/32) via rules TRUST-to-VPN-AD-Auth
  and DEN-CardTerminals-to-PCI

They are not allowed to communicate with any other destination, as per the
"DEN-CardTerminals-Block-All-Other" rule which denies all traffic except
for the specified PCI processor.
```

**log_start audit** — factual attribute lookup, reliable:

```
Q: Which rules on branch-atl-fw01 have log_start disabled?

Based on the output, the rules that have log_start disabled are:

1. TRUST-to-VPN-AD-Auth
2. TRUST-to-VPN-CorpApps
3. VOIP-to-DC-CallManager
4. TRUST-SaaS-Direct-Strict
```

**Multi-device question — hallucination failure:**

```
Q: Which branches allow RDP to the corporate network?

Tool call failed. The corporate firewall configuration file
'corp_edge_fw01.conf' was not found...
```

The model invented a filename instead of calling `list_firewall_configs` first.
This is the failure mode the agentic loop is meant to prevent — but `llama3.1:8b`
sometimes skips the discovery step on open-ended multi-device questions. Workaround:
name the file in the question, or use `qwen2.5-coder:14b` which follows the
list-first instruction more reliably.

### Which models work well

| Model | Tool calling | Notes |
|-------|-------------|-------|
| `llama3.1:8b` | ✓ Good | Reliable on single-device factual lookups |
| `qwen2.5-coder:7b` | ~ Mixed | Strong JSON reasoning; inconsistent tool dispatch |
| `qwen2.5-coder:14b` | ✓ Best | Follows list-first instruction; slow (~35s) |
| `qwen2.5-coder:1.5b` | ✗ Unreliable | Skips tool calls or malforms JSON args |
| `llama3.2:latest` | ~ OK | Weaker on multi-hop tool sequences |

### The local-vs-hosted tradeoff in practice

From the benchmark results (see `bench/README.md`):

- **`llama3.1:8b` at 27 tok/s** — good for single-device factual lookups during lab
  work: "which rules on X have Y?" where X is a known filename.
- **Claude (hosted)** — use for cross-device analysis, shadow rule detection, or
  anything requiring multi-step reasoning over structured data. The shadowed-rule
  finding on the Atlanta branch (Rule 3 shadowed by Rule 2, defeating the SOX audit
  intent) is the kind of result that needs frontier quality to catch reliably.
- **Batch pattern** — use `llama3.1:8b` locally to scan all 9 configs for a specific
  attribute (e.g. all rules where `log_start=false`); feed the shortlist to Claude
  for interpretation.

---

## Architecture summary

```
Claude Code / Claude Desktop / Ollama bridge
         │  MCP over SSE
         ▼
 ┌───────────────────────┐
 │  mcp-firewall         │  container (port 8001 → 8000)
 │  FastMCP + server.py  │
 │  parsers/panos.py     │
 └──────────┬────────────┘
            │  read-only bind mount
            ▼
 data/firewall-configs/*.conf   (9 PAN-OS configs, Meridian Financial)
```
