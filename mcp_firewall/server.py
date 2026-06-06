"""
MCP Firewall Analyzer — FastMCP server (SSE transport).

Tools exposed:
  list_firewall_configs()         → list of available .conf filenames
  parse_firewall_config(filename) → structured rules dict (PAN-OS set format)
  diff_configs(filename_a, filename_b) → structured diff between two configs

Connect from Claude Code:
  claude mcp add firewall-mcp --transport sse http://localhost:8001/sse

Connect from Claude Desktop (settings.json mcpServers):
  { "firewall-mcp": { "url": "http://localhost:8001/sse" } }

Environment:
  CONFIGS_DIR   directory containing .conf files (default: /configs)
  PORT          SSE listen port inside the container (default: 8000)
"""

import os
from pathlib import Path

import chromadb
import ollama
from fastmcp import FastMCP

from parsers.panos import parse as _parse_panos

CONFIGS_DIR  = Path(os.getenv("CONFIGS_DIR", "/configs"))
CHROMA_URL   = os.getenv("CHROMA_URL", "http://localhost:8000")
OLLAMA_URL   = os.getenv("OLLAMA_URL", "http://localhost:11434")
COLLECTION   = "firewall-rules"
EMBED_MODEL  = "nomic-embed-text"

mcp = FastMCP(
    name="firewall-analyzer",
    instructions=(
        "You have access to Palo Alto firewall configuration files. "
        "Call list_firewall_configs() first to see what is available, "
        "then parse_firewall_config(filename) to get the structured ruleset. "
        "Security rules are returned in policy order (position 1 = first match). "
        "Address objects and groups are included so you can resolve names to IPs. "
        "Use diff_configs(filename_a, filename_b) to compare two configs and see "
        "what rules, objects, or groups changed between them. "
        "Use search_firewall_rules(query) for cross-device semantic search — "
        "it searches all 9 firewalls at once and is ideal for compliance questions, "
        "thematic queries, or when you don't know which device holds the relevant rules."
    ),
)


@mcp.tool()
def list_firewall_configs() -> list[str]:
    """Return the filenames of all Palo Alto configs available for analysis."""
    if not CONFIGS_DIR.is_dir():
        return []
    return sorted(p.name for p in CONFIGS_DIR.glob("*.conf"))


@mcp.tool()
def parse_firewall_config(filename: str) -> dict:
    """
    Parse a PAN-OS set-format config file and return its structured ruleset.

    Args:
        filename: bare filename (e.g. "cloud-edge-fw01.conf") as returned by
                  list_firewall_configs(). No path separators allowed.

    Returns a dict with:
      device          – hostname from config header comment
      zones           – list of zone names
      address_objects – {name: ip/prefix} mapping
      address_groups  – {name: [member, ...]} mapping
      security_rules  – ordered list of rule dicts (position, name, from_zones,
                        to_zones, source, destination, application, service,
                        action, profile_group, log_start, log_end, description, tags)
      nat_rules       – ordered list of NAT rule dicts
    """
    return _parse_panos(_validate_filename(filename))


def _validate_filename(filename: str) -> Path:
    if "/" in filename or "\\" in filename or ".." in filename:
        raise ValueError(f"Invalid filename: {filename!r}")
    path = CONFIGS_DIR / filename
    if not path.exists():
        raise FileNotFoundError(f"{filename} not found in {CONFIGS_DIR}")
    return path


def _diff_rules(rules_a: list[dict], rules_b: list[dict]) -> dict:
    """Return added/removed/modified/reordered diffs for a rule list."""
    POLICY_FIELDS = ("from_zones", "to_zones", "source", "destination",
                     "application", "service", "action", "profile_group",
                     "log_start", "log_end")

    by_name_a = {r["name"]: r for r in rules_a}
    by_name_b = {r["name"]: r for r in rules_b}

    added = [r for r in rules_b if r["name"] not in by_name_a]
    removed = [r for r in rules_a if r["name"] not in by_name_b]

    modified = []
    for name in by_name_a:
        if name not in by_name_b:
            continue
        ra, rb = by_name_a[name], by_name_b[name]
        changes = []
        for field in POLICY_FIELDS:
            va, vb = ra.get(field), rb.get(field)
            if va != vb:
                changes.append({"field": field, "before": va, "after": vb})
        if changes:
            modified.append({"name": name, "changes": changes})

    # Track position shifts for rules present in both
    common = [n for n in (r["name"] for r in rules_a) if n in by_name_b]
    reordered = []
    for name in common:
        pos_a = by_name_a[name]["position"]
        pos_b = by_name_b[name]["position"]
        if pos_a != pos_b:
            reordered.append({"name": name, "position_before": pos_a, "position_after": pos_b})

    return {"added": added, "removed": removed, "modified": modified, "reordered": reordered}


def _diff_mapping(map_a: dict, map_b: dict) -> dict:
    """Return added/removed/modified diffs for address objects or groups."""
    added = {k: v for k, v in map_b.items() if k not in map_a}
    removed = {k: v for k, v in map_a.items() if k not in map_b}
    modified = {
        k: {"before": map_a[k], "after": map_b[k]}
        for k in map_a
        if k in map_b and map_a[k] != map_b[k]
    }
    return {"added": added, "removed": removed, "modified": modified}


@mcp.tool()
def diff_configs(filename_a: str, filename_b: str) -> dict:
    """
    Compare two PAN-OS config files and return a structured diff.

    Args:
        filename_a: baseline config filename (e.g. "dc-edge-fw01_2025-06-15.conf")
        filename_b: target config filename   (e.g. "dc-edge-fw01.conf")

    Returns a dict with:
      config_a / config_b   – filenames compared
      security_rules        – {added, removed, modified, reordered}
      nat_rules             – {added, removed, modified, reordered}
      address_objects       – {added, removed, modified}
      address_groups        – {added, removed, modified}
      summary               – human-readable counts of each change category
    """
    path_a = _validate_filename(filename_a)
    path_b = _validate_filename(filename_b)

    a = _parse_panos(path_a)
    b = _parse_panos(path_b)

    sec_diff = _diff_rules(a["security_rules"], b["security_rules"])
    nat_diff = _diff_rules(a["nat_rules"], b["nat_rules"])
    obj_diff = _diff_mapping(a["address_objects"], b["address_objects"])
    grp_diff = _diff_mapping(a["address_groups"], b["address_groups"])

    summary = {
        "security_rules_added": len(sec_diff["added"]),
        "security_rules_removed": len(sec_diff["removed"]),
        "security_rules_modified": len(sec_diff["modified"]),
        "security_rules_reordered": len(sec_diff["reordered"]),
        "nat_rules_added": len(nat_diff["added"]),
        "nat_rules_removed": len(nat_diff["removed"]),
        "nat_rules_modified": len(nat_diff["modified"]),
        "address_objects_added": len(obj_diff["added"]),
        "address_objects_removed": len(obj_diff["removed"]),
        "address_objects_modified": len(obj_diff["modified"]),
        "address_groups_added": len(grp_diff["added"]),
        "address_groups_removed": len(grp_diff["removed"]),
        "address_groups_modified": len(grp_diff["modified"]),
    }

    return {
        "config_a": filename_a,
        "config_b": filename_b,
        "security_rules": sec_diff,
        "nat_rules": nat_diff,
        "address_objects": obj_diff,
        "address_groups": grp_diff,
        "summary": summary,
    }


@mcp.tool()
def search_firewall_rules(query: str, top_k: int = 5) -> list[dict]:
    """
    Semantic search over all firewall rules across every device.

    Embeds the query with nomic-embed-text and returns the top-k most
    semantically similar rules from all 9 firewalls combined. Use this
    for cross-device questions, compliance queries, or when you don't
    know which device holds the relevant rules.

    Args:
        query:  natural language — e.g. "PCI egress controls" or
                "rules allowing inbound from internet"
        top_k:  results to return (default 5, max 20)

    Returns a list of dicts, each with:
      device  – firewall hostname
      rule    – rule name
      action  – allow / deny
      tags    – compliance tags (PCI-DSS, SOX, etc.)
      text    – full rule text: zones, resolved addresses, applications
    """
    top_k = min(top_k, 20)
    try:
        chroma_host, chroma_port = CHROMA_URL.rsplit(":", 1)
        chroma_host = chroma_host.removeprefix("http://").removeprefix("https://")
        client = chromadb.HttpClient(host=chroma_host, port=int(chroma_port))
        collection = client.get_collection(COLLECTION)
    except Exception as exc:
        return [{"error": f"ChromaDB unavailable: {exc}. Is it seeded? Run: uv run python rag/seed_rag.py"}]

    try:
        resp = ollama.Client(host=OLLAMA_URL).embed(model=EMBED_MODEL, input=[query])
        embedding = resp["embeddings"][0]
    except Exception as exc:
        return [{"error": f"Ollama embedding failed ({OLLAMA_URL}): {exc}"}]

    results = collection.query(query_embeddings=[embedding], n_results=top_k)
    out = []
    for doc, meta in zip(results["documents"][0], results["metadatas"][0]):
        out.append({
            "device": meta["device"],
            "rule":   meta["rule"],
            "action": meta["action"],
            "tags":   meta.get("tags", ""),
            "text":   doc,
        })
    return out


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8000"))
    mcp.run(transport="sse", host="0.0.0.0", port=port)
