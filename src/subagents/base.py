"""Shared MCP client setup and agentic loop used by all subagents."""

import json
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncGenerator

import anthropic
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from rich.console import Console

console = Console()

MODEL = "claude-sonnet-4-6"
_SERVER_SCRIPT = str(Path(__file__).parent.parent / "mcp_server" / "server.py")


def get_client() -> anthropic.Anthropic:
    return anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])


@asynccontextmanager
async def mcp_session() -> AsyncGenerator[ClientSession, None]:
    """Async context manager that spawns the MCP server and returns a ready session."""
    params = StdioServerParameters(
        command="python",
        args=[_SERVER_SCRIPT],
        env={
            **os.environ,
            "MCP_SANDBOX_DIR": os.getenv("MCP_SANDBOX_DIR", "./sandbox"),
        },
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            yield session


async def list_mcp_tools(
    session: ClientSession,
    allowed: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Fetch tools from MCP server and convert to Anthropic tool format.

    If `allowed` is provided, only those tool names are returned (subagent scoping).
    """
    result = await session.list_tools()
    tools = []
    for t in result.tools:
        if allowed and t.name not in allowed:
            continue
        tools.append(
            {
                "name": t.name,
                "description": t.description or "",
                "input_schema": t.inputSchema,
            }
        )
    return tools


async def call_mcp_tool(
    session: ClientSession, name: str, arguments: dict[str, Any]
) -> str:
    """Call an MCP tool and return its string result."""
    result = await session.call_tool(name, arguments=arguments)
    parts = []
    for content in result.content:
        if hasattr(content, "text"):
            parts.append(content.text)
    return "\n".join(parts) if parts else "(no output)"


async def run_agent_loop(
    *,
    session: ClientSession,
    system: str,
    user_message: str,
    allowed_tools: set[str] | None = None,
    agent_name: str,
) -> tuple[str, dict[str, Any]]:
    """
    Run a single-agent agentic loop backed by MCP tools.

    Returns (final_text, usage_stats).
    """
    client = get_client()
    tools = await list_mcp_tools(session, allowed=allowed_tools)

    messages: list[dict[str, Any]] = [{"role": "user", "content": user_message}]

    # Cache the static system prompt — saves tokens on repeated subagent calls
    system_blocks: list[dict[str, Any]] = [
        {
            "type": "text",
            "text": system,
            "cache_control": {"type": "ephemeral"},
        }
    ]

    total_input = total_output = cache_read = cache_write = 0
    tool_calls_made: list[str] = []
    start = time.perf_counter()

    while True:
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=4096,
            system=system_blocks,
            messages=messages,
            tools=tools,
            betas=["prompt-caching-2024-07-31"],
        )

        u = response.usage
        total_input += u.input_tokens
        total_output += u.output_tokens
        cache_read += getattr(u, "cache_read_input_tokens", 0) or 0
        cache_write += getattr(u, "cache_creation_input_tokens", 0) or 0

        tool_uses = [b for b in response.content if b.type == "tool_use"]
        text_blocks = [b for b in response.content if b.type == "text"]

        if response.stop_reason == "end_turn" or not tool_uses:
            final_text = " ".join(b.text for b in text_blocks).strip()
            break

        # Execute each tool via MCP and collect results
        messages.append({"role": "assistant", "content": response.content})
        tool_results = []
        for tu in tool_uses:
            tool_calls_made.append(tu.name)
            console.print(
                f"    [dim cyan][{agent_name}] -> {tu.name}({json.dumps(tu.input)[:100]})[/dim cyan]"
            )
            output = await call_mcp_tool(session, tu.name, tu.input)
            tool_results.append(
                {
                    "type": "tool_result",
                    "tool_use_id": tu.id,
                    "content": output,
                }
            )
        messages.append({"role": "user", "content": tool_results})

    elapsed = time.perf_counter() - start

    # Cost estimate using Sonnet 4 pricing
    cost = (
        (total_input / 1_000_000) * 3.0
        + (total_output / 1_000_000) * 15.0
        - (cache_read / 1_000_000) * 2.7
    )

    stats = {
        "agent": agent_name,
        "input_tokens": total_input,
        "output_tokens": total_output,
        "cache_read_tokens": cache_read,
        "cache_write_tokens": cache_write,
        "tool_calls": tool_calls_made,
        "latency_s": round(elapsed, 2),
        "cost_estimate_usd": round(cost, 6),
    }
    return final_text, stats
