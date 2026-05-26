"""MCP server exposing sandboxed filesystem and git tools to Claude agents."""

import os
import subprocess
from pathlib import Path

from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

load_dotenv()

# Resolve sandbox directory once at startup; agents cannot escape it
_raw = os.getenv("MCP_SANDBOX_DIR", "./sandbox")
SANDBOX_DIR = Path(_raw).resolve()
SANDBOX_DIR.mkdir(parents=True, exist_ok=True)

mcp = FastMCP("dev-assistant-tools")


def _safe_path(path: str) -> Path:
    """Resolve path and verify it stays inside the sandbox."""
    resolved = (SANDBOX_DIR / path).resolve()
    if not str(resolved).startswith(str(SANDBOX_DIR)):
        raise PermissionError(f"Access denied: '{path}' resolves outside the sandbox")
    return resolved


@mcp.tool()
def read_file(path: str) -> str:
    """Read the contents of a file within the sandbox directory.

    Args:
        path: Relative path from the sandbox root (e.g. 'src/main.py')
    """
    target = _safe_path(path)
    if not target.exists():
        return f"ERROR: File not found: {path}"
    if not target.is_file():
        return f"ERROR: Not a file: {path}"
    try:
        return target.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return f"ERROR: Cannot read binary file: {path}"


@mcp.tool()
def list_files(directory: str = ".", pattern: str = "**/*") -> str:
    """List files in a sandbox directory matching a glob pattern.

    Args:
        directory: Relative path from sandbox root to search in (default: '.')
        pattern: Glob pattern to match (default: '**/*' — all files recursively)
    """
    target = _safe_path(directory)
    if not target.exists():
        return f"ERROR: Directory not found: {directory}"
    if not target.is_dir():
        return f"ERROR: Not a directory: {directory}"

    matches = sorted(
        p for p in target.glob(pattern) if p.is_file()
    )

    if not matches:
        return f"No files found matching '{pattern}' in '{directory}'"

    lines = []
    for p in matches:
        rel = p.relative_to(SANDBOX_DIR)
        size = p.stat().st_size
        lines.append(f"{rel}  ({size} bytes)")

    return "\n".join(lines)


@mcp.tool()
def git_log(n_commits: int = 10, directory: str = ".") -> str:
    """Return the last N git commits for the sandbox repository.

    Args:
        n_commits: Number of commits to return (default: 10, max: 50)
        directory: Relative path from sandbox root (default: '.')
    """
    n_commits = min(max(1, n_commits), 50)  # clamp to [1, 50]
    target = _safe_path(directory)

    result = subprocess.run(
        ["git", "log", f"-{n_commits}", "--pretty=format:%h  %ad  %an  %s", "--date=short"],
        cwd=str(target),
        capture_output=True,
        text=True,
        timeout=10,
    )

    if result.returncode != 0:
        return f"ERROR: git log failed: {result.stderr.strip()}"

    output = result.stdout.strip()
    return output if output else "No commits found"


if __name__ == "__main__":
    print(f"Starting MCP dev-assistant-tools server")
    print(f"Sandbox directory: {SANDBOX_DIR}")
    mcp.run()
