"""Code reviewer subagent — reads files, returns structured issue list."""

import json

from mcp import ClientSession

from .base import mcp_session, run_agent_loop
from .models import CodeReviewResponse

SYSTEM_PROMPT = """You are an expert Python code reviewer. Your job is to:
1. Read the requested file(s) using the read_file tool
2. Identify bugs, security vulnerabilities, style issues, and unsafe patterns
3. Respond ONLY with a JSON object matching this schema (no markdown fences):

{
  "issues": ["<issue description>", ...],
  "summary": "<one paragraph summary of the code quality>",
  "severity": "low" | "medium" | "high"
}

Severity rules:
- high: security vulnerability, data loss risk, or runtime crash
- medium: logic bug, missing error handling, or significant style problem
- low: minor style, readability, or naming issues only

Be specific: include line numbers and exact variable names when relevant."""

ALLOWED_TOOLS = {"read_file"}


async def review_code(task: str, session: ClientSession | None = None) -> CodeReviewResponse:
    """
    Review code described by `task`.

    If `session` is provided (orchestrator reuse), it is used directly.
    Otherwise a new MCP session is spawned for standalone use.
    """

    async def _run(s: ClientSession) -> CodeReviewResponse:
        text, _ = await run_agent_loop(
            session=s,
            system=SYSTEM_PROMPT,
            user_message=task,
            allowed_tools=ALLOWED_TOOLS,
            agent_name="code_reviewer",
        )
        try:
            data = json.loads(text)
            return CodeReviewResponse(**data)
        except Exception:
            # Graceful degradation: wrap raw text in a response
            return CodeReviewResponse(
                issues=[text],
                summary="Could not parse structured response.",
                severity="low",
            )

    if session is not None:
        return await _run(session)
    async with mcp_session() as s:
        return await _run(s)


async def review_code_with_stats(
    task: str, session: ClientSession | None = None
) -> tuple[CodeReviewResponse, dict]:
    """Same as review_code but also returns usage stats."""

    async def _run(s: ClientSession) -> tuple[CodeReviewResponse, dict]:
        text, stats = await run_agent_loop(
            session=s,
            system=SYSTEM_PROMPT,
            user_message=task,
            allowed_tools=ALLOWED_TOOLS,
            agent_name="code_reviewer",
        )
        try:
            data = json.loads(text)
            return CodeReviewResponse(**data), stats
        except Exception:
            return CodeReviewResponse(
                issues=[text], summary="Parse error", severity="low"
            ), stats

    if session is not None:
        return await _run(session)
    async with mcp_session() as s:
        return await _run(s)
