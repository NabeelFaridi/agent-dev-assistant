"""Documentation finder subagent — searches codebase for relevant context."""

import json

from mcp import ClientSession

from .base import mcp_session, run_agent_loop
from .models import DocFinderResponse

SYSTEM_PROMPT = """You are an expert at navigating Python codebases to find documentation and context.

Your workflow:
1. Use list_files to discover what's in the project (start with directory='.' pattern='**/*.py')
2. Use list_files with pattern='**/*.md' or '**/*.rst' to find docs
3. Use read_file to read the most relevant files
4. Synthesize what you found

Respond ONLY with a JSON object (no markdown fences):

{
  "relevant_files": ["<relative path>", ...],
  "extracted_context": "<synthesized context: what you found and how it relates to the query>"
}

Be thorough: check docstrings, README, inline comments, and type annotations."""

ALLOWED_TOOLS = {"list_files", "read_file"}


async def find_docs(task: str, session: ClientSession | None = None) -> DocFinderResponse:
    async def _run(s: ClientSession) -> DocFinderResponse:
        text, _ = await run_agent_loop(
            session=s,
            system=SYSTEM_PROMPT,
            user_message=task,
            allowed_tools=ALLOWED_TOOLS,
            agent_name="doc_finder",
        )
        try:
            data = json.loads(text)
            return DocFinderResponse(**data)
        except Exception:
            return DocFinderResponse(relevant_files=[], extracted_context=text)

    if session is not None:
        return await _run(session)
    async with mcp_session() as s:
        return await _run(s)


async def find_docs_with_stats(
    task: str, session: ClientSession | None = None
) -> tuple[DocFinderResponse, dict]:
    async def _run(s: ClientSession) -> tuple[DocFinderResponse, dict]:
        text, stats = await run_agent_loop(
            session=s,
            system=SYSTEM_PROMPT,
            user_message=task,
            allowed_tools=ALLOWED_TOOLS,
            agent_name="doc_finder",
        )
        try:
            data = json.loads(text)
            return DocFinderResponse(**data), stats
        except Exception:
            return DocFinderResponse(relevant_files=[], extracted_context=text), stats

    if session is not None:
        return await _run(session)
    async with mcp_session() as s:
        return await _run(s)
