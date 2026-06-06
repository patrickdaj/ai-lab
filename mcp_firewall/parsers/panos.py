"""
PAN-OS set-format config parser.

Handles the CLI "set" output exported from a Palo Alto firewall or Panorama.
Each config object is spread across multiple lines keyed by name; this parser
groups them, normalises list values, and returns a structured dict the MCP
tools can hand directly to an LLM.
"""

import re
from collections import defaultdict
from pathlib import Path

# ── line-level regexes ────────────────────────────────────────────────────────

_SECURITY_RULE = re.compile(
    r'^set rulebase security rules "([^"]+)"\s+(\S+)\s+(.*)'
)
_NAT_RULE = re.compile(
    r'^set rulebase nat rules "([^"]+)"\s+(\S+)\s+(.*)'
)
_ADDRESS = re.compile(r'^set address (\S+) ip-netmask (\S+)')
_ADDRESS_GRP = re.compile(r'^set address-group (\S+) static \[([^\]]+)\]')
_ZONE = re.compile(r'^set zone (\S+) network layer3')
_DEVICE_COMMENT = re.compile(r'^#\s*Device\s*:\s*(\S+)')


def _parse_value(raw: str) -> list[str] | str:
    """Return a list for bracket-enclosed values, a bare string otherwise."""
    raw = raw.strip()
    if raw.startswith("["):
        inner = raw[1 : raw.rfind("]")].strip()
        return [v for v in inner.split() if v]
    if raw.startswith('"') and raw.endswith('"'):
        return raw[1:-1]
    return raw


def _ensure_list(v: object) -> list[str]:
    if isinstance(v, list):
        return v
    return [v] if v else []


def _build_security_rule(position: int, name: str, fields: dict) -> dict:
    ps = fields.get("profile-setting", "")
    profile_group = (
        ps[len("group ") :].strip()
        if isinstance(ps, str) and ps.startswith("group ")
        else None
    )
    return {
        "position": position,
        "name": name,
        "from_zones": _ensure_list(fields.get("from", [])),
        "to_zones": _ensure_list(fields.get("to", [])),
        "source": _ensure_list(fields.get("source", [])),
        "destination": _ensure_list(fields.get("destination", [])),
        "application": _ensure_list(fields.get("application", [])),
        "service": _ensure_list(fields.get("service", [])),
        "action": fields.get("action", "unknown"),
        "profile_group": profile_group,
        "log_setting": fields.get("log-setting"),
        "log_start": fields.get("log-start") == "yes",
        "log_end": fields.get("log-end") == "yes",
        "description": fields.get("description", ""),
        "tags": _ensure_list(fields.get("tag", [])),
    }


def _build_nat_rule(position: int, name: str, fields: dict) -> dict:
    return {
        "position": position,
        "name": name,
        "from_zones": _ensure_list(fields.get("from", [])),
        "to_zones": _ensure_list(fields.get("to", [])),
        "source": _ensure_list(fields.get("source", [])),
        "destination": _ensure_list(fields.get("destination", [])),
        "service": fields.get("service"),
        "description": fields.get("description", ""),
        "tags": _ensure_list(fields.get("tag", [])),
    }


def parse(path: str | Path) -> dict:
    """
    Parse a PAN-OS set-format config file.

    Returns a dict with keys:
      device, zones, address_objects, address_groups,
      security_rules (ordered list), nat_rules (ordered list)
    """
    address_objects: dict[str, str] = {}
    address_groups: dict[str, list[str]] = {}
    zones: list[str] = []
    device_name: str | None = None

    sec_fields: dict[str, dict] = defaultdict(dict)
    sec_order: list[str] = []
    nat_fields: dict[str, dict] = defaultdict(dict)
    nat_order: list[str] = []

    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue

            if line.startswith("#"):
                m = _DEVICE_COMMENT.match(line)
                if m:
                    device_name = m.group(1)
                continue

            if m := _ADDRESS.match(line):
                address_objects[m.group(1)] = m.group(2)
                continue

            if m := _ADDRESS_GRP.match(line):
                address_groups[m.group(1)] = m.group(2).split()
                continue

            if m := _ZONE.match(line):
                z = m.group(1)
                if z not in zones:
                    zones.append(z)
                continue

            if m := _SECURITY_RULE.match(line):
                name, field, raw_val = m.group(1), m.group(2), m.group(3)
                if name not in sec_order:
                    sec_order.append(name)
                sec_fields[name][field] = _parse_value(raw_val)
                continue

            if m := _NAT_RULE.match(line):
                name, field, raw_val = m.group(1), m.group(2), m.group(3)
                if name not in nat_order:
                    nat_order.append(name)
                nat_fields[name][field] = _parse_value(raw_val)
                continue

    security_rules = [
        _build_security_rule(i, name, sec_fields[name])
        for i, name in enumerate(sec_order, 1)
    ]
    nat_rules = [
        _build_nat_rule(i, name, nat_fields[name])
        for i, name in enumerate(nat_order, 1)
    ]

    return {
        "device": device_name or Path(path).stem,
        "zones": zones,
        "address_objects": address_objects,
        "address_groups": address_groups,
        "security_rules": security_rules,
        "nat_rules": nat_rules,
    }
