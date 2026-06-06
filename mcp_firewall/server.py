"""
MCP Firewall Analyzer — FastMCP server (SSE transport).

Tools exposed:
  list_firewall_configs()         → list of available .conf filenames
  parse_firewall_config(filename) → structured rules dict (PAN-OS set format)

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

from fastmcp import FastMCP

from parsers.panos import parse as _parse_panos

CONFIGS_DIR = Path(os.getenv("CONFIGS_DIR", "/configs"))

mcp = FastMCP(
    name="firewall-analyzer",
    instructions=(
        "You have access to Palo Alto firewall configuration files. "
        "Call list_firewall_configs() first to see what is available, "
        "then parse_firewall_config(filename) to get the structured ruleset. "
        "Security rules are returned in policy order (position 1 = first match). "
        "Address objects and groups are included so you can resolve names to IPs."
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
    if "/" in filename or "\\" in filename or ".." in filename:
        raise ValueError(f"Invalid filename: {filename!r}")

    path = CONFIGS_DIR / filename
    if not path.exists():
        raise FileNotFoundError(f"{filename} not found in {CONFIGS_DIR}")

    return _parse_panos(path)


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8000"))
    mcp.run(transport="sse", host="0.0.0.0", port=port)
