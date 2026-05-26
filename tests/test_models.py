"""Tests for subagent response models."""

import pytest
from pydantic import ValidationError

from src.subagents.models import CodeReviewResponse, DocFinderResponse, TestGeneratorResponse


class TestCodeReviewResponse:
    def test_valid_high_severity(self) -> None:
        r = CodeReviewResponse(issues=["SQL injection on line 5"], summary="Dangerous", severity="high")
        assert r.severity == "high"
        assert len(r.issues) == 1

    def test_valid_empty_issues(self) -> None:
        r = CodeReviewResponse(issues=[], summary="Looks good", severity="low")
        assert r.issues == []

    def test_invalid_severity_rejected(self) -> None:
        with pytest.raises(ValidationError):
            CodeReviewResponse(issues=[], summary="x", severity="critical")


class TestDocFinderResponse:
    def test_valid_response(self) -> None:
        r = DocFinderResponse(relevant_files=["README.md"], extracted_context="Found docs")
        assert "README.md" in r.relevant_files

    def test_empty_files_allowed(self) -> None:
        r = DocFinderResponse(relevant_files=[], extracted_context="Nothing found")
        assert r.relevant_files == []


class TestTestGeneratorResponse:
    def test_valid_response(self) -> None:
        r = TestGeneratorResponse(
            test_code="def test_foo(): assert 1 == 1",
            coverage_notes="Covers happy path",
        )
        assert "test_foo" in r.test_code
