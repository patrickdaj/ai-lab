"""
rag_chat.py — interactive RAG chat over Meridian firewall configs.

Embeds the question with nomic-embed-text, retrieves top-k matching rules
from ChromaDB, injects them as context, and sends a grounded prompt to an
Ollama chat model. No hallucinated filenames — every claim is anchored to
an actual rule in the collection.

Usage:
    uv run python rag/rag_chat.py
    uv run python rag/rag_chat.py --model qwen2.5-coder:7b
    uv run python rag/rag_chat.py --top-k 5
    uv run python rag/rag_chat.py --question "which rules block PCI egress?"
"""

import argparse
import sys
from pathlib import Path

import ollama
import chromadb
from chromadb import EmbeddingFunction, Documents, Embeddings

COLLECTION   = "firewall-rules"
EMBED_MODEL  = "nomic-embed-text"
CHAT_MODEL   = "llama3.1:8b"
TOP_K        = 5

SYSTEM_PROMPT = """\
You are a firewall policy analyst for Meridian Financial Services.
Answer questions using ONLY the firewall rules provided in the context below.
For each claim, cite the exact device name and rule name in brackets, e.g. [dc-seg-fw01 / PCI-Block-All-Other].
If the provided rules are insufficient to answer the question fully, say so — do not invent rules or devices."""


class OllamaEF(EmbeddingFunction):
    def __call__(self, input: Documents) -> Embeddings:
        resp = ollama.embed(model=EMBED_MODEL, input=list(input))
        return resp["embeddings"]


def retrieve(collection: chromadb.Collection, question: str, top_k: int) -> str:
    results = collection.query(query_texts=[question], n_results=top_k)
    chunks = []
    for doc, meta in zip(results["documents"][0], results["metadatas"][0]):
        chunks.append(f"--- [{meta['device']} / {meta['rule']}] ---\n{doc}")
    return "\n\n".join(chunks)


def answer(question: str, context: str, model: str) -> str:
    user_msg = f"Context (retrieved firewall rules):\n\n{context}\n\nQuestion: {question}"
    response = ollama.chat(
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user",   "content": user_msg},
        ],
    )
    return response["message"]["content"]


def run_once(question: str, collection: chromadb.Collection, model: str, top_k: int) -> None:
    context = retrieve(collection, question, top_k)
    reply = answer(question, context, model)
    print(f"\n{reply}\n")


def interactive_loop(collection: chromadb.Collection, model: str, top_k: int) -> None:
    print(f"RAG chat — model: {model}, top-k: {top_k}")
    print("Type your question and press Enter. Ctrl-C or 'quit' to exit.\n")
    while True:
        try:
            question = input("You: ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nBye.")
            break
        if not question or question.lower() in {"quit", "exit"}:
            break
        run_once(question, collection, model, top_k)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model",    default=CHAT_MODEL)
    parser.add_argument("--top-k",   type=int, default=TOP_K)
    parser.add_argument("--question", default=None,
                        help="Answer a single question and exit")
    args = parser.parse_args()

    client = chromadb.HttpClient(host="localhost", port=8000)
    try:
        collection = client.get_or_create_collection(COLLECTION, embedding_function=OllamaEF())
    except Exception as exc:
        sys.exit(f"Cannot connect to ChromaDB: {exc}\nIs `docker compose up -d` running?")

    count = collection.count()
    if count == 0:
        sys.exit("Collection is empty — run `uv run python seed_rag.py` first.")
    print(f"Connected to '{COLLECTION}' ({count} rules).")

    if args.question:
        run_once(args.question, collection, args.model, args.top_k)
    else:
        interactive_loop(collection, args.model, args.top_k)


if __name__ == "__main__":
    main()
