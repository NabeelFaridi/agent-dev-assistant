"""Unit tests for the MCP server tools (no network, no Claude API)."""

import os
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest


@pytest.fixture()
def sandbox(tmp_path: Path) -> Path:
    """Temporary sandbox directory with sample files."""
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.py").write_text("def hello():\n    return 'world'\n")
    (tmp_path / "src" / "utils.py").write_text("import os\n\ndef get_env(k):\n    return os.getenv(k)\n")
    (tmp_path / "README.md").write_text("# Test project\n")
    (tmp_path / "binary.bin").write_bytes(b"\xff\xfe binary data")
    return tmp_path


def _import_server(sandbox_path: str):
    """Import server module with sandbox env set."""
    with patch.dict(os.environ, {"MCP_SANDBOX_DIR": sandbox_path}):
        # Re-import to pick up new env var
        import importlib
        import sys
        sys.modules.pop("src.mcp_server.server", None)
        from src.mcp_server import server as s
        importlib.reload(s)
        return s


class TestReadFile:
    def test_reads_existing_file(self, sandbox: Path) -> None:
        s = _import_server(str(sandbox))
        result = s.read_file("src/main.py")
        assert "def hello" in result

    def test_missing_file_returns_error(self, sandbox: Path) -> None:
        s = _import_server(str(sandbox))
        result = s.read_file("nonexistent.py")
        assert "ERROR" in result

    def test_path_traversal_blocked(self, sandbox: Path) -> None:
        s = _import_server(str(sandbox))
        with pytest.raises(PermissionError):
            s.read_file("../../../etc/passwd")

    def test_binary_file_returns_error(self, sandbox: Path) -> None:
        s = _import_server(str(sandbox))
        result = s.read_file("binary.bin")
        assert "ERROR" in result


class TestListFiles:
    def test_lists_python_files(self, sandbox: Path) -> None:
        s = _import_server(str(sandbox))
        result = s.list_files("src", "**/*.py")
        assert "main.py" in result
        assert "utils.py" in result

    def test_lists_markdown_files(self, sandbox: Path) -> None:
        s = _import_server(str(sandbox))
        result = s.list_files(".", "**/*.md")
        assert "README.md" in result

    def test_missing_directory_returns_error(self, sandbox: Path) -> None:
        s = _import_server(str(sandbox))
        result = s.list_files("does_not_exist")
        assert "ERROR" in result

    def test_empty_glob_returns_message(self, sandbox: Path) -> None:
        s = _import_server(str(sandbox))
        result = s.list_files(".", "**/*.rb")
        assert "No files found" in result

    def test_path_traversal_blocked(self, sandbox: Path) -> None:
        s = _import_server(str(sandbox))
        with pytest.raises(PermissionError):
            s.list_files("../../")


class TestGitLog:
    def test_no_git_repo_returns_error(self, sandbox: Path) -> None:
        s = _import_server(str(sandbox))
        result = s.git_log(5)
        assert "ERROR" in result

    def test_n_commits_clamped(self, sandbox: Path) -> None:
        s = _import_server(str(sandbox))
        # Should not raise even with extreme values
        result = s.git_log(0)
        assert isinstance(result, str)
        result = s.git_log(9999)
        assert isinstance(result, str)
