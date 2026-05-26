"""
Orchestrator — receives a user prompt, plans which subagents to call,
delegates, collects results, and synthesizes a final answer.
"""

import asyncio
import json
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import anthropic
import typer
from dotenv import load_dotenv
from rich.console import Console
from rich.panel import Panel
from rich.tree import Tree

from .subagents.base import MODEL, mcp_session
from .subagents.code_reviewer import review_code_with_stats
from .subagents.doc_finder import find_docs_with_stats
from .subagents.test_generator import generate_tests_with_stats

load_dotenv()

app = typer.Typer(help="Multi-agent developer assistant powered by Claude + MCP")
console = Console()

LOG_DIR = Path(os.getenv("LOG_DIR", "./logs"))

# ── Planning ─────────────────────────────────────────────────────────────────

PLANNER_SYSTEM = """You are an orchestrator for a multi-agent developer assistant.

Available subagents:
- code_reviewer: Reviews Python source files for bugs, security issues, style problems.
  Input: a task string describing which file(s) to review.
- doc_finder: Searches the codebase for documentation and context on a topic.
  Input: a task string describing what to look for.
- test_generator: Generates pytest test cases for given Python source files.
  Input: a task string describing which file(s) to generate tests for.

Given a user request, respond ONLY with a JSON array of steps (no markdown fences):

[
  {"agent": "code_reviewer" | "doc_finder" | "test_generator", "task": "<task string for that agent>"},
  ...
]

Rules:
- Only include agents that are genuinely needed for this request.
- Order matters: doc_finder results can inform reviewer or test_generator tasks.
- If the request is purely about documentation, use only doc_finder.
- Keep task strings self-contained — the subagent won't see the original user prompt.
"""


async def plan_steps(user_prompt: str) -> list[dict[str, str]]:
    """Ask Claude to produce an ordered list of subagent steps."""
    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    response = client.messages.create(
        model=MODEL,
        max_tokens=512,
        system=PLANNER_SYSTEM,
        messages=[{"role": "user", "content": user_prompt}],
    )
    text = response.content[0].text.strip()
    try:
        steps = json.loads(text)
        if not isinstance(steps, list):
            raise ValueError("Expected a JSON array")
        return steps
    except Exception as exc:
        console.print(f"[red]Planner returned invalid JSON: {exc}[/red]")
        console.print(f"[dim]{text}[/dim]")
        return []


# ── Execution ─────────────────────────────────────────────────────────────────

SYNTHESIZER_SYSTEM = """You are a senior developer reviewing the outputs from multiple AI subagents.
Synthesize their findings into a clear, actionable final response for the user.
Be concise but thorough. Use markdown formatting where helpful."""


async def synthesize(user_prompt: str, agent_outputs: list[dict[str, Any]]) -> str:
    client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    context = json.dumps(agent_outputs, indent=2)
    response = client.messages.create(
        model=MODEL,
        max_tokens=2048,
        system=SYNTHESIZER_SYSTEM,
        messages=[
            {
                "role": "user",
                "content": (
                    f"Original user request:\n{user_prompt}\n\n"
                    f"Subagent outputs:\n{context}"
                ),
            }
        ],
    )
    return response.content[0].text.strip()


async def run_orchestrator(user_prompt: str) -> dict[str, Any]:
    """Full orchestration pipeline. Returns a transcript dict."""
    run_start = time.perf_counter()
    timestamp = datetime.now().isoformat()

    console.print()
    console.print(Panel(f"[bold]{user_prompt}[/bold]", title="User Request", border_style="blue"))

    # Step 1 — Planning
    console.print("\n[bold yellow]Planning...[/bold yellow]")
    steps = await plan_steps(user_prompt)
    if not steps:
        console.print("[red]No steps produced by planner. Exiting.[/red]")
        return {}

    tree = Tree("[bold]Orchestrator plan[/bold]")
    for s in steps:
        tree.add(f"[cyan]{s['agent']}[/cyan]: {s['task'][:80]}")
    console.print(tree)

    # Step 2 — Execute subagents (share one MCP session for efficiency)
    all_stats: list[dict[str, Any]] = []
    agent_outputs: list[dict[str, Any]] = []

    async with mcp_session() as session:
        for step in steps:
            agent = step["agent"]
            task = step["task"]
            console.print(f"\n[bold green]Running {agent}...[/bold green]")

            if agent == "code_reviewer":
                result, stats = await review_code_with_stats(task, session=session)
                output = result.model_dump()
            elif agent == "doc_finder":
                result, stats = await find_docs_with_stats(task, session=session)
                output = result.model_dump()
            elif agent == "test_generator":
                result, stats = await generate_tests_with_stats(task, session=session)
                output = result.model_dump()
            else:
                console.print(f"[red]Unknown agent: {agent}[/red]")
                continue

            all_stats.append(stats)
            agent_outputs.append({"agent": agent, "task": task, "output": output})
            _print_stats(stats)

    # Step 3 — Synthesize
    console.print("\n[bold yellow]Synthesizing final answer...[/bold yellow]")
    final = await synthesize(user_prompt, agent_outputs)

    console.print()
    console.print(Panel(final, title="Final Answer", border_style="green"))

    # Step 4 — Totals
    total_elapsed = time.perf_counter() - run_start
    _print_totals(all_stats, total_elapsed)

    # Step 5 — Save transcript
    transcript = {
        "timestamp": timestamp,
        "user_prompt": user_prompt,
        "plan": steps,
        "agent_outputs": agent_outputs,
        "stats": all_stats,
        "final_answer": final,
        "total_latency_s": round(total_elapsed, 2),
    }
    _save_transcript(transcript, timestamp)
    return transcript


# ── Display helpers ───────────────────────────────────────────────────────────

def _print_stats(stats: dict[str, Any]) -> None:
    cache_pct = (
        round(stats["cache_read_tokens"] / max(stats["input_tokens"], 1) * 100, 1)
        if stats["input_tokens"]
        else 0
    )
    console.print(
        f"  [dim]tokens in={stats['input_tokens']} out={stats['output_tokens']} "
        f"cache_hit={stats['cache_read_tokens']} ({cache_pct}%) "
        f"latency={stats['latency_s']}s "
        f"cost=${stats['cost_estimate_usd']:.5f}[/dim]"
    )


def _print_totals(all_stats: list[dict[str, Any]], elapsed: float) -> None:
    total_in = sum(s["input_tokens"] for s in all_stats)
    total_out = sum(s["output_tokens"] for s in all_stats)
    total_cache = sum(s["cache_read_tokens"] for s in all_stats)
    total_cost = sum(s["cost_estimate_usd"] for s in all_stats)
    cache_pct = round(total_cache / max(total_in, 1) * 100, 1)

    console.print()
    console.print(
        Panel(
            f"[bold]Total:[/bold] {len(all_stats)} subagents | "
            f"in={total_in} out={total_out} | "
            f"cache_hit={total_cache} ([green]{cache_pct}%[/green]) | "
            f"cost=[bold]${total_cost:.5f}[/bold] | "
            f"wall_time={elapsed:.1f}s",
            title="Observability",
            border_style="dim",
        )
    )


def _save_transcript(transcript: dict[str, Any], timestamp: str) -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    safe_ts = timestamp.replace(":", "-").replace(".", "-")
    path = LOG_DIR / f"{safe_ts}.json"
    path.write_text(json.dumps(transcript, indent=2), encoding="utf-8")
    console.print(f"[dim]Transcript saved: {path}[/dim]")


# ── CLI ───────────────────────────────────────────────────────────────────────

@app.command()
def main(
    prompt: str = typer.Argument(..., help="Task for the developer assistant"),
    log_dir: str = typer.Option("./logs", "--log-dir", help="Directory for JSON transcripts"),
) -> None:
    """Run the multi-agent developer assistant on PROMPT."""
    global LOG_DIR
    LOG_DIR = Path(log_dir)

    if not os.getenv("ANTHROPIC_API_KEY"):
        console.print("[red]Error: ANTHROPIC_API_KEY is not set.[/red]")
        raise typer.Exit(1)

    asyncio.run(run_orchestrator(prompt))


if __name__ == "__main__":
    app()
