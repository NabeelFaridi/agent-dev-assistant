"""Shared response models for all subagents."""

from typing import Literal
from pydantic import BaseModel


class CodeReviewResponse(BaseModel):
    issues: list[str]
    summary: str
    severity: Literal["low", "medium", "high"]


class DocFinderResponse(BaseModel):
    relevant_files: list[str]
    extracted_context: str


class TestGeneratorResponse(BaseModel):
    test_code: str
    coverage_notes: str
