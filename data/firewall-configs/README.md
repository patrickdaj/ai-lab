# Meridian Financial Services (fictional) — Firewall Config Corpus

Fictional company used as the RAG seed corpus for the MCP firewall tool (Week 1).
All IPs, hostnames, and keys are fabricated. Configs are PAN-OS set-command format.

---

## Company Overview

**Meridian Financial Services** *(fictional)* — payment processing, wealth management, brokerage.
~1,200 employees. PCI-DSS, SOX, and GLBA compliance requirements.

---

## Topology

```
                        ┌─────────────────────────────────────┐
                        │           INTERNET                  │
                        └──┬──────────────────┬───────────────┘
                           │                  │
                    198.51.100.2        203.0.113.10
                    ┌──────┴──────┐    ┌──────┴──────┐
                    │dc-edge-fw01 │    │cloud-edge-fw01│
                    │ (HA w/ fw02)│    │  (AWS VPC)  │
                    └──────┬──────┘    └──────┬──────┘
                     TRANSIT            CLOUD-TRANSIT
                    ┌──────┴──────┐    ┌──────┴──────┐
                    │dc-seg-fw01  │    │cloud-seg-fw01│
                    └─┬──┬──┬──┬─┘    └──────┬──────┘
                    CORP PROD PCI DEV      APP  DB

    IPSec Spokes (all connect to dc-edge-fw01 VPN zone):
    ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐
    │branch-nyc│ │branch-dal│ │branch-sea│ │branch-atl│ │branch-den│
    └──────────┘ └──────────┘ └──────────┘ └──────────┘ └──────────┘
```

---

## IP Addressing

### Data Center (Chicago)

| Segment | Network | Notes |
|---------|---------|-------|
| DMZ | 10.10.10.0/24 | Web, mail, external DNS |
| CORP | 10.10.20.0/24 | Corporate workstations, file servers |
| PROD | 10.10.30.0/24 | Production application servers |
| PCI | 10.10.40.0/24 | Card processing — strict controls |
| DEV | 10.10.50.0/24 | Development / test environment |
| MGMT | 10.10.100.0/24 | Network/security management |
| DC-TRANSIT | 10.10.254.0/30 | dc-edge to dc-seg transit link |
| VPN-Tunnels | 10.200.0.0/24 | IPSec tunnel interface /30 pairs |

DC public IPs (fictional TEST-NET-2): `198.51.100.0/28`
- dc-edge-fw01 outside: `198.51.100.2`
- dc-edge-fw02 outside: `198.51.100.3` (HA passive)
- Floating VIP: `198.51.100.4`

### Cloud (AWS us-east-1)

| Segment | Network | Notes |
|---------|---------|-------|
| CLOUD-DMZ | 172.16.10.0/24 | API gateway, WAF, CDN origin |
| CLOUD-APP | 172.16.20.0/24 | Application tier (ECS/EC2) |
| CLOUD-DB | 172.16.30.0/24 | RDS, ElastiCache |
| CLOUD-MGMT | 172.16.100.0/24 | Bastion, monitoring |
| CLOUD-TRANSIT | 172.16.254.0/30 | cloud-edge to cloud-seg transit |

Cloud public EIP: `203.0.113.10` (cloud-edge-fw01)

### Branch Offices

| Location | LAN | Tunnel /30 (branch side) | WAN IP |
|----------|-----|--------------------------|--------|
| New York (NYC) | 192.168.10.0/24 | 10.200.1.2/30 | 203.0.113.100 |
| Dallas (DAL) | 192.168.20.0/24 | 10.200.2.2/30 | 203.0.113.101 |
| Seattle (SEA) | 192.168.30.0/24 | 10.200.3.2/30 | 203.0.113.102 |
| Atlanta (ATL) | 192.168.40.0/24 | 10.200.4.2/30 | 203.0.113.103 |
| Denver (DEN) | 192.168.50.0/24 | 10.200.5.2/30 | 203.0.113.104 |

### IPSec Tunnel Pairs (DC side)

| Tunnel | DC Interface | Branch/Cloud | Peer WAN IP |
|--------|-------------|--------------|-------------|
| tunnel.1 | 10.200.1.1/30 | NYC | 203.0.113.100 |
| tunnel.2 | 10.200.2.1/30 | DAL | 203.0.113.101 |
| tunnel.3 | 10.200.3.1/30 | SEA | 203.0.113.102 |
| tunnel.4 | 10.200.4.1/30 | ATL | 203.0.113.103 |
| tunnel.5 | 10.200.5.1/30 | DEN | 203.0.113.104 |
| tunnel.10 | 10.200.10.1/30 | Cloud | 203.0.113.10 |

---

## Firewall Inventory

| Hostname | Role | PAN-OS | Location | File |
|----------|------|--------|----------|------|
| dc-edge-fw01 | DC Internet edge (HA active) | 11.1.3 | Chicago DC | dc-edge-fw01.conf |
| dc-edge-fw02 | DC Internet edge (HA passive) | 11.1.3 | Chicago DC | dc-edge-fw02.conf |
| dc-seg-fw01 | DC internal segmentation | 11.1.3 | Chicago DC | dc-seg-fw01.conf |
| cloud-edge-fw01 | Cloud Internet edge | 11.1.3 | AWS us-east-1 | cloud-edge-fw01.conf |
| cloud-seg-fw01 | Cloud internal segmentation | 11.1.3 | AWS us-east-1 | cloud-seg-fw01.conf |
| branch-nyc-fw01 | NYC branch IPSec spoke | 11.1.2 | New York | branch-nyc-fw01.conf |
| branch-dal-fw01 | Dallas branch IPSec spoke | 11.1.2 | Dallas | branch-dal-fw01.conf |
| branch-sea-fw01 | Seattle branch IPSec spoke | 11.1.2 | Seattle | branch-sea-fw01.conf |
| branch-atl-fw01 | Atlanta branch IPSec spoke | 11.1.2 | Atlanta | branch-atl-fw01.conf |
| branch-den-fw01 | Denver branch IPSec spoke | 11.1.2 | Denver | branch-den-fw01.conf |

---

## Security Profiles

Referenced across all configs:

| Profile Group | AV | Anti-Spyware | Vuln Protection | URL Filtering | WildFire |
|--------------|-----|-------------|----------------|--------------|---------|
| Strict-Security | Strict | Strict | Strict | Strict | Enabled |
| Standard-Security | Default | Strict | Strict | Moderate | Enabled |
| Outbound-Only | Default | Default | Default | Moderate | Enabled |
| PCI-Security | Strict | Strict | Strict | Strict | Enabled |

Log setting: `Panorama-Logging` (Panorama at 10.10.100.10)
