"""
demo.py — drive the firewall-mcp server with a local Ollama model.

Connects to the MCP SSE endpoint, fetches tool definitions, and runs a small
agentic loop so the model can call list_firewall_configs / parse_firewall_config
as many times as it needs before answering.

Usage:
    uv run python mcp_firewall/demo.py
    uv run python mcp_firewall/demo.py --model qwen2.5-coder:7b
    uv run python mcp_firewall/demo.py --model llama3.1:8b --question "your question"
"""

import argparse
import asyncio
import json

import ollama
from mcp import ClientSession
from mcp.client.sse import sse_client

MCP_URL = "http://localhost:8001/sse"
DEFAULT_MODEL = "llama3.1:8b"

DEMO_QUESTIONS = [
    "List the available firewall configs.",
    "Which branches allow RDP to the corporate network?",
    "Which rules on branch-atl-fw01 have log_start disabled?",
]


async def ask(prompt: str, model: str = DEFAULT_MODEL) -> str:
    async with sse_client(MCP_URL) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            tools_result = await session.list_tools()
            ollama_tools = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.inputSchema,
                    },
                }
                for t in tools_result.tools
            ]

            messages = [{"role": "user", "content": prompt}]

            while True:
                response = ollama.chat(
                    model=model,
                    messages=messages,
                    tools=ollama_tools,
                )
                msg = response["message"]
                messages.append(msg)

                if not msg.get("tool_calls"):
                    return msg["content"]

                for tc in msg["tool_calls"]:
                    name = tc["function"]["name"]
                    args = tc["function"]["arguments"]
                    if isinstance(args, str):
                        args = json.loads(args)
                    result = await session.call_tool(name, args)
                    tool_output = (
                        result.content[0].text if result.content else "{}"
                    )
                    messages.append({"role": "tool", "content": tool_output})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--question", default=None)
    args = parser.parse_args()

    questions = [args.question] if args.question else DEMO_QUESTIONS
    for q in questions:
        print(f"\n{'─'*60}")
        print(f"Q: {q}")
        print(f"{'─'*60}")
        answer = asyncio.run(ask(q, model=args.model))
        print(answer)


if __name__ == "__main__":
    main()
