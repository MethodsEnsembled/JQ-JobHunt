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
    remote_preference: str = "remote"
    experience_level: str = "senior"
    exclude_keywords: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=lambda: ["indeed", "linkedin"])
    lever_companies: list[str] = field(default_factory=list)
    greenhouse_companies: list[str] = field(default_factory=list)


@dataclass
class FiltersConfig:
    min_salary: int | None = None
    max_applications_per_run: int = 20
    require_easy_apply: bool = False
    hours_old: int = 168
    results_per_search: int = 15


@dataclass
class LLMConfig:
    # Local vLLM (future)
    local_url: str = "http://localhost:8000/v1"
    local_model: str = "meta-llama/Llama-3.1-8B-Instruct"
    # Cloud provider
    cloud_provider: str = "anthropic"
    cloud_api_key_env: str = "ANTHROPIC_API_KEY"
    cloud_model: str = "claude-haiku-4-5-20251001"
    cloud_base_url: str | None = None
    # Routing: task_type -> "local" | "cloud"
    routing: dict[str, str] = field(default_factory=lambda: {
        "scoring": "cloud",
        "parsing": "cloud",
        "extraction": "cloud",
        "resume_tailoring": "cloud",
        "cover_letter": "cloud",
        "complex_reasoning": "cloud",
    })


@dataclass
class ResumeTailoringConfig:
    enabled: bool = True
    max_changes: str = "moderate"


@dataclass
class ApplicationConfig:
    auto_approve: bool = False
    dry_run: bool = True


@dataclass
class AppConfig:
    resume_path: Path = field(default_factory=lambda: Path("resumes/base_resume.pdf"))
    name: str = ""
    location: str = ""
    search: SearchConfig = field(default_factory=SearchConfig)
    filters: FiltersConfig = field(default_factory=FiltersConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)
    resume_tailoring: ResumeTailoringConfig = field(default_factory=ResumeTailoringConfig)
    application: ApplicationConfig = field(default_factory=ApplicationConfig)


def load_config(path: Path | str = "config.yaml") -> AppConfig:
    """Load and validate config from a YAML file."""
    import yaml

    config_path = Path(path)
    if not config_path.exists():
        raise FileNotFoundError(f"Config file not found: {config_path.absolute()}")

    with config_path.open(encoding="utf-8") as f:
        raw: dict[str, Any] = yaml.safe_load(f) or {}

    profile = raw.get("profile", {})
    search_raw = raw.get("search", {})
    filters_raw = raw.get("filters", {})
    llm_raw = raw.get("llm", {})
    tailoring_raw = raw.get("resume_tailoring", {})
    app_raw = raw.get("application", {})

    search = SearchConfig(
        titles=search_raw.get("titles", []),
        keywords=[k for k in search_raw.get("keywords", []) if k],
        locations=search_raw.get("locations", ["Remote"]),
        remote_preference=search_raw.get("remote_preference", "remote"),
        experience_level=search_raw.get("experience_level", "senior"),
        exclude_keywords=search_raw.get("exclude_keywords", []),
        sources=search_raw.get("sources", ["indeed", "linkedin"]),
        lever_companies=search_raw.get("lever_companies", []),
        greenhouse_companies=search_raw.get("greenhouse_companies", []),
    )

    filters = FiltersConfig(
        min_salary=filters_raw.get("min_salary"),
        max_applications_per_run=filters_raw.get("max_applications_per_run", 20),
        require_easy_apply=filters_raw.get("require_easy_apply", False),
        hours_old=filters_raw.get("hours_old", 168),
        results_per_search=filters_raw.get("results_per_search", 15),
    )

    routing_raw = llm_raw.get("routing", {})
    default_routing = {
        "scoring": "cloud", "parsing": "cloud", "extraction": "cloud",
        "resume_tailoring": "cloud", "cover_letter": "cloud", "complex_reasoning": "cloud",
    }
    llm = LLMConfig(
        local_url=llm_raw.get("local_url", "http://localhost:8000/v1"),
        local_model=llm_raw.get("local_model", "meta-llama/Llama-3.1-8B-Instruct"),
        cloud_provider=llm_raw.get("cloud_provider", "anthropic"),
        cloud_api_key_env=llm_raw.get("cloud_api_key_env", "ANTHROPIC_API_KEY"),
        cloud_model=llm_raw.get("cloud_model", "claude-haiku-4-5-20251001"),
        cloud_base_url=llm_raw.get("cloud_base_url"),
        routing={**default_routing, **routing_raw},
    )

    return AppConfig(
        resume_path=Path(profile.get("resume_path", "resumes/base_resume.pdf")),
        name=profile.get("name", ""),
        location=profile.get("location", ""),
        search=search,
        filters=filters,
        llm=llm,
        resume_tailoring=ResumeTailoringConfig(
            enabled=tailoring_raw.get("enabled", True),
            max_changes=tailoring_raw.get("max_changes", "moderate"),
        ),
        application=ApplicationConfig(
            auto_approve=app_raw.get("auto_approve", False),
            dry_run=app_raw.get("dry_run", True),
        ),
    )
