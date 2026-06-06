# MCP Firewall Analyzer

FastMCP server exposing 9 fictional Meridian Financial PAN-OS configs as structured tools.
For client connection instructions (Claude Code, Claude Desktop, Continue) see
the [ai-lab README](../README.md).

---

## Files

```
mcp_firewall/
├── server.py          FastMCP server — four tools
├── demo.py            Ollama bridge — drives the server with a local model
├── parsers/
│   └── panos.py       PAN-OS set-command parser (regex → structured dict)
├── Dockerfile         python:3.12-slim, listens on port 8000
└── requirements.txt   fastmcp, chromadb, ollama
```

Configs are in `../data/firewall-configs/` (9 devices, read-only bind mount).

---

## Tool reference

### `list_firewall_configs()`
Returns sorted `.conf` filenames available on the server.

```json
["branch-atl-fw01.conf", "branch-dal-fw01.conf", ..., "dc-seg-fw01.conf"]
```

### `parse_firewall_config(filename)`
Full structured parse of one PAN-OS config:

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

Rules in **policy order** (position 1 = first match). Address objects and groups
included so names resolve to IPs without a follow-up call.

### `diff_configs(filename_a, filename_b)`
Structured diff of added/removed/modified/reordered security rules, NAT rules,
address objects, and address groups — plus a human-readable summary count.

Useful for comparing dated backups against current policy:
```bash
# e.g. dc-edge-fw01_2025-06-15.conf vs dc-edge-fw01.conf
```

### `search_firewall_rules(query, top_k=5)`
**RAG-powered semantic search across all 9 devices at once.** Embeds the query
with `nomic-embed-text` via Ollama, queries ChromaDB, returns top-k rules with
device, rule name, action, compliance tags, and full rule text.

Use for cross-device and compliance questions where you don't know which device
holds the relevant rules. Requires ChromaDB to be seeded first:
```bash
uv run python rag/seed_rag.py
```

Example response:
```json
[
  {
    "device": "dc-seg-fw01",
    "rule": "PCI-CardServers-to-VisaNet",
    "action": "allow",
    "tags": "PCI-Scope,Card-Network,Egress",
    "text": "Device: dc-seg-fw01  Rule #18: PCI-CardServers-to-VisaNet\n..."
  }
]
```

---

## Rebuilding

After editing `server.py` or `parsers/panos.py`:

```bash
cd projects/ai-lab
docker compose build mcp-firewall && docker compose up -d mcp-firewall
docker compose logs -f mcp-firewall
```

---

## Ollama bridge (`demo.py`)

Ollama doesn't speak MCP natively. `demo.py` connects to the MCP server via the
Python SDK, translates tools to Ollama format, and runs an agentic loop.

```bash
uv run python mcp_firewall/demo.py
uv run python mcp_firewall/demo.py --model qwen2.5-coder:7b
uv run python mcp_firewall/demo.py --question "your question here"
```

### Live runs (`llama3.1:8b`)

**Single-device factual lookup:**
```
Q: On branch-den-fw01, what destinations are the card terminals allowed to reach?

The card terminals (DEN-CardTerminals) are allowed to reach:
* PCI-CardProcessor-01 (10.10.40.10/32) and PCI-CardProcessor-02 (10.10.40.11/32)

Rule DEN-CardTerminals-Block-All-Other denies everything else.
```

**Attribute audit:**
```
Q: Which rules on branch-atl-fw01 have log_start disabled?

1. TRUST-to-VPN-AD-Auth
2. TRUST-to-VPN-CorpApps
3. VOIP-to-DC-CallManager
4. TRUST-SaaS-Direct-Strict
```

**Multi-device hallucination (known failure mode):**
```
Q: Which branches allow RDP to the corporate network?

Tool call failed. 'corp_edge_fw01.conf' was not found...
```

Model invented a filename. Fix: name the file explicitly, or use
`search_firewall_rules` for cross-device questions.

### Model comparison

| Model | Tool calling | Notes |
|-------|-------------|-------|
| `llama3.1:8b` | ✓ Good | Reliable on single-device factual lookups |
| `qwen2.5-coder:14b` | ✓ Best | Follows list-first instruction; slow (~35s) |
| `qwen2.5-coder:7b` | ~ Mixed | Strong JSON reasoning; inconsistent dispatch |
| `qwen2.5-coder:1.5b` | ✗ Unreliable | Skips tool calls or malforms JSON args |
| `llama3.2:latest` | ~ OK | Weaker on multi-hop sequences |
