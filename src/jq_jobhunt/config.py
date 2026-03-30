"""Configuration loading and validation."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class SearchConfig:
    titles: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    locations: list[str] = field(default_factory=list)
    exclude_keywords: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)


@dataclass
class ResumeTailoringConfig:
    enabled: bool = True
    model: str = "claude-haiku-4-5-20251001"
    max_changes: str = "moderate"


@dataclass
class ApplicationConfig:
    auto_approve: bool = False
    dry_run: bool = True


@dataclass
class AppConfig:
    resume_path: Path = Path("resumes/base_resume.pdf")
    search: SearchConfig = field(default_factory=SearchConfig)
    filters: dict[str, Any] = field(default_factory=dict)
    resume_tailoring: ResumeTailoringConfig = field(default_factory=ResumeTailoringConfig)
    application: ApplicationConfig = field(default_factory=ApplicationConfig)


def load_config(path: Path | str = "config.yaml") -> AppConfig:
    """Load and validate config from a YAML file.

    Raises:
        FileNotFoundError: if the config file does not exist.
        ValueError: if required fields are missing or invalid.
    """
    # TODO: implement YAML parsing (PyYAML or ruamel.yaml — TBD)
    raise NotImplementedError("config loading not yet implemented")
