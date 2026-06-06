# RAG Firewall Chat

Semantic search over all 99 fictional Meridian Financial security rules using
`nomic-embed-text` + ChromaDB. Every answer cites `[device / rule-name]` —
no hallucinated filenames or invented policies.

For setup and seeding, see the [ai-lab README](../README.md).

---

## Live examples

### Cross-device thematic queries

No need to name a device — all 99 rules are searched at once.

```
Q: What VPN authentication rules exist across all branches?

[branch-dal-fw01 / TRUST-to-VPN-AD-Auth], [branch-nyc-fw01 / TRUST-to-VPN-AD-Auth],
[branch-sea-fw01 / TRUST-to-VPN-AD-Auth], [branch-den-fw01 / TRUST-to-VPN-AD-Auth],
and [branch-atl-fw01 / TRUST-to-VPN-AD-Auth].

These rules allow active-directory, kerberos, ldap, and dns applications from
different branches to authenticate against the DC-CORP-DCs.
```

### Compliance and tag-based queries

```
Q: Which rules are compliance-related, like SOX or PCI?

[branch-atl-fw01 / ATL-Compliance-to-CompliancePortal] and
[dc-seg-fw01 / PCI-AuditLogs-to-Splunk]

The first rule is related to SOX and allows access for regulatory reporting
purposes, while the second is part of a PCI DSS requirement.
```

### Thematic summary

```
Q: Summarize how the PCI zone is isolated from the rest of the network.

* Corporate LAN has no access [dc-seg-fw01 / CORP-Block-PCI-All].
* Branch offices have zero access [dc-seg-fw01 / Branch-Block-PCI-All]
  — except Denver card terminals [branch-den-fw01 / DEN-CardTerminals-to-PCI].
* Dev zone blocked [dc-seg-fw01 / DEV-Block-PCI-All].
* PCI default deny [dc-seg-fw01 / PCI-Block-All-Other].
* No direct internet — egress via controlled proxy only
  [dc-edge-fw01 / TRANSIT-PCI-Block-Internet].
```

### Honest "I don't know"

When retrieved chunks don't cover the question, the model says so:

```
Q: Which branch firewalls allow outbound DNS to the internet?

Insufficient information. The provided rules do not specify outbound traffic
for the branch firewalls. I cannot determine if any allow outbound DNS.
```

Bumping `--top-k 10` often recovers answers for edge cases like this.

---

## Script options

```
uv run python rag/rag_chat.py [OPTIONS]

  --model MODEL       Ollama chat model (default: llama3.1:8b)
  --top-k N           Rules to retrieve per question (default: 5)
  --question TEXT     Answer one question and exit; omit for interactive loop
```

```
uv run python rag/seed_rag.py [OPTIONS]

  --reset             Drop the existing collection and re-seed from scratch
```

---

## RAG vs MCP — when to use which

The MCP server's `search_firewall_rules` tool *is* RAG — it hits the same
ChromaDB collection. The difference is where the synthesis happens:

| | `rag_chat.py` | `search_firewall_rules` (MCP) |
|-|---------------|-------------------------------|
| Who synthesizes | `rag_chat.py` calls `ollama.chat()` | The client model (Claude, Continue, etc.) |
| Use when | Standalone experimentation | Inside any MCP-connected client |

For the deeper question of RAG vs structured MCP parsing:

| Dimension | `search_firewall_rules` / RAG | `parse_firewall_config` / MCP |
|-----------|-------------------------------|-------------------------------|
| Search scope | All 99 rules at once | One device per call |
| Query style | Semantic similarity | Model chooses which file to open |
| Data fidelity | Pre-rendered text chunks | Full raw config, any field |
| Policy order | Lost | Preserved (position numbers) |
| NAT rules | Not embedded | Included |
| Best for | Cross-device, compliance, thematic | Precise single-device lookup |
| Failure mode | Misses rules outside top-k | Hallucinated filename on multi-device |

**Use them together:** RAG finds candidate devices and rules, MCP drills in.

```
# 1. RAG identifies candidates
uv run python rag/rag_chat.py --question "which devices have rules touching the PCI zone?"
# → dc-seg-fw01, dc-edge-fw01, branch-den-fw01

# 2. MCP gets the full ruleset for deeper analysis
uv run python mcp_firewall/demo.py \
  --question "parse branch-den-fw01.conf and explain the card terminal isolation"
```

---

## Architecture

```
rag/seed_rag.py
  ../mcp_firewall/parsers/panos.py  ← reuses the same PAN-OS parser
       │ parse each .conf (9 current, backups skipped)
       ▼
  rule_to_text()    one text chunk per security rule (zones + resolved IPs + apps)
       │ OllamaEF  →  ollama.embed()  →  nomic-embed-text
       ▼
  ChromaDB          firewall-rules collection (99 vectors)
       ▲
       │ query_embeddings=[embed(question)]  →  cosine similarity  →  top-k
       │
  rag/rag_chat.py   inject chunks as context  →  ollama.chat()  →  cited answer
  server.py         search_firewall_rules()   →  return chunks  →  client model
```
