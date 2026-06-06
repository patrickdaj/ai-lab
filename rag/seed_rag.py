"""
seed_rag.py — load all firewall configs into ChromaDB via nomic-embed-text.

Each security rule becomes one document: device + zones + addresses + apps +
description, rich enough that semantic queries like "rules touching the DMZ"
or "PCI egress controls" retrieve the right rules.

Usage:
    uv run python rag/seed_rag.py            # seed + run built-in test queries
    uv run python rag/seed_rag.py --reset    # drop collection and re-seed from scratch
"""

import argparse
import re
import sys
from pathlib import Path

_BACKUP = re.compile(r'_\d{4}-\d{2}-\d{2}\.conf$')

import ollama
import chromadb
from chromadb import EmbeddingFunction, Documents, Embeddings

sys.path.insert(0, str(Path(__file__).parent.parent / "mcp_firewall"))
from parsers.panos import parse as parse_config

CONFIGS_DIR  = Path(__file__).parent.parent / "data" / "firewall-configs"
COLLECTION   = "firewall-rules"
EMBED_MODEL  = "nomic-embed-text"


class OllamaEF(EmbeddingFunction):
    """Thin wrapper so ChromaDB auto-embeds at upsert/query time."""
    def __call__(self, input: Documents) -> Embeddings:
        resp = ollama.embed(model=EMBED_MODEL, input=list(input))
        return resp["embeddings"]

TEST_QUERIES = [
    "rules touching the DMZ",
    "PCI zone egress controls",
    "which rules block inbound from the internet",
]


def rule_to_text(device: str, rule: dict, addr_obj: dict, addr_grp: dict) -> str:
    """Convert a parsed security rule dict to a searchable text chunk."""

    def resolve(names: list[str]) -> str:
        parts = []
        for n in names:
            if n in addr_grp:
                ips = [addr_obj.get(m, m) for m in addr_grp[n]]
                parts.append(f"{n} ({', '.join(ips)})")
            elif n in addr_obj:
                parts.append(f"{n} ({addr_obj[n]})")
            else:
                parts.append(n)
        return ", ".join(parts) or "any"

    return (
        f"Device: {device}  Rule #{rule['position']}: {rule['name']}\n"
        f"Action: {rule['action']}  "
        f"Zones: {', '.join(rule['from_zones'])} → {', '.join(rule['to_zones'])}\n"
        f"Source: {resolve(rule['source'])}\n"
        f"Destination: {resolve(rule['destination'])}\n"
        f"Applications: {', '.join(rule['application'])}\n"
        f"Description: {rule['description']}\n"
        f"Tags: {', '.join(rule['tags'])}"
    )


def seed(collection: chromadb.Collection) -> int:
    docs, ids, metas = [], [], []
    for conf in sorted(c for c in CONFIGS_DIR.glob("*.conf") if not _BACKUP.search(c.name)):
        parsed = parse_config(conf)
        device = parsed["device"]
        addr_obj = parsed["address_objects"]
        addr_grp = parsed["address_groups"]
        for rule in parsed["security_rules"]:
            doc_id = f"{device}::{rule['name']}"
            docs.append(rule_to_text(device, rule, addr_obj, addr_grp))
            ids.append(doc_id)
            metas.append({
                "device": device,
                "rule": rule["name"],
                "action": rule["action"],
                "tags": ",".join(rule["tags"]),
            })
    collection.upsert(documents=docs, ids=ids, metadatas=metas)
    return len(docs)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true",
                        help="Drop existing collection before seeding")
    args = parser.parse_args()

    client = chromadb.HttpClient(host="localhost", port=8000)

    if args.reset:
        try:
            client.delete_collection(COLLECTION)
            print(f"Dropped existing '{COLLECTION}' collection.")
        except Exception:
            pass

    collection = client.get_or_create_collection(COLLECTION, embedding_function=OllamaEF())
    print(f"Seeding '{COLLECTION}' from {CONFIGS_DIR} …")
    n = seed(collection)
    current = [c for c in CONFIGS_DIR.glob("*.conf") if not _BACKUP.search(c.name)]
    print(f"Upserted {n} rules across {len(current)} configs.\n")

    print("── Test queries ──────────────────────────────────────")
    for q in TEST_QUERIES:
        results = collection.query(query_texts=[q], n_results=3)
        print(f"\nQ: {q!r}")
        for doc, meta in zip(results["documents"][0], results["metadatas"][0]):
            print(f"  [{meta['device']} / {meta['rule']}]")
            # print first two lines of chunk for context
            preview = "\n    ".join(doc.splitlines()[:2])
            print(f"    {preview}")


if __name__ == "__main__":
    main()
