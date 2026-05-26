"""Test generator subagent — reads source files and writes pytest test cases."""

import json

from mcp import ClientSession

from .base import mcp_session, run_agent_loop
from .models import TestGeneratorResponse

SYSTEM_PROMPT = """You are an expert Python test engineer specializing in pytest.

Your workflow:
1. Use read_file to read the source file(s) mentioned in the task
2. Identify all public functions and classes
3. Write comprehensive pytest test cases covering:
   - Happy path (normal inputs)
   - Edge cases (empty inputs, boundary values)
   - Error cases (invalid types, missing params)
4. Use pytest fixtures, parametrize where appropriate
5. Mock external dependencies with unittest.mock

Respond ONLY with a JSON object (no markdown fences):

{
  "test_code": "<complete, runnable pytest file as a string>",
  "coverage_notes": "<what's tested and what's intentionally excluded and why>"
}

The test_code must be valid Python that could be saved directly as test_<module>.py."""

ALLOWED_TOOLS = {"read_file"}


async def generate_tests(
    task: str, session: ClientSession | None = None
) -> TestGeneratorResponse:
    async def _run(s: ClientSession) -> TestGeneratorResponse:
        text, _ = await run_agent_loop(
            session=s,
            system=SYSTEM_PROMPT,
            user_message=task,
            allowed_tools=ALLOWED_TOOLS,
            agent_name="test_generator",
        )
        try:
            data = json.loads(text)
            return TestGeneratorResponse(**data)
        except Exception:
            return TestGeneratorResponse(test_code=text, coverage_notes="Parse error.")

    if session is not None:
        return await _run(session)
    async with mcp_session() as s:
        return await _run(s)


async def generate_tests_with_stats(
    task: str, session: ClientSession | None = None
) -> tuple[TestGeneratorResponse, dict]:
    async def _run(s: ClientSession) -> tuple[TestGeneratorResponse, dict]:
        text, stats = await run_agent_loop(
            session=s,
            system=SYSTEM_PROMPT,
            user_message=task,
            allowed_tools=ALLOWED_TOOLS,
            agent_name="test_generator",
        )
        try:
            data = json.loads(text)
            return TestGeneratorResponse(**data), stats
        except Exception:
            return TestGeneratorResponse(test_code=text, coverage_notes="Parse error."), stats

    if session is not None:
        return await _run(session)
    async with mcp_session() as s:
        return await _run(s)
