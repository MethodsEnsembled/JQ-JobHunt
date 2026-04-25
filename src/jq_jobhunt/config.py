"""Configuration loading and validation."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class SearchConfig:
    name: str = "default"
    label: str = "Job Search"

    # Job board query params
    titles: list[str] = field(default_factory=list)
    search_query_suffix: str = ""           # appended to each title when querying job boards
    keywords: list[str] = field(default_factory=list)
    keywords_required: list[str] = field(default_factory=list)  # at least one must appear
    locations: list[str] = field(default_factory=lambda: ["Remote"])
    remote_preference: str = "remote"       # remote | hybrid | onsite
    experience_level: str = "senior"
    exclude_keywords: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=lambda: ["indeed", "linkedin"])
    require_title_match: bool = True        # if False, skip title-matching filter post-scrape

    # Secondary sources (company-specific ATS)
    lever_companies: list[str] = field(default_factory=list)
    greenhouse_companies: list[str] = field(default_factory=list)

    # Scoring
    scoring_context: str = ""              # injected into LLM scoring prompt
    nyc_big_tech_companies: list[str] = field(default_factory=list)  # get premium treatment
    top_n: int = 2                         # number of proposals to display


@dataclass
class FiltersConfig:
    min_salary: int | None = None
    max_applications_per_run: int = 30
    require_easy_apply: bool = False
    hours_old: int = 168
    results_per_search: int = 15


@dataclass
class LLMConfig:
    local_url: str = "http://127.0.0.1:8000/v1"
    local_model: str = "vllm-local"
    local_max_tokens: int = 400          # cap generation length for local tasks
    local_description_chars: int = 3000  # truncate JD text before sending locally
    cloud_provider: str = "anthropic"
    cloud_api_key_env: str = "ANTHROPIC_API_KEY"
    cloud_model: str = "claude-haiku-4-5-20251001"
    cloud_base_url: str | None = None
    routing: dict[str, str] = field(default_factory=lambda: {
        "scoring": "local",
        "parsing": "local",
        "extraction": "local",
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
    current_title: str = ""
    current_company: str = ""
    current_level: str = ""
    location: str = ""
    searches: list[SearchConfig] = field(default_factory=list)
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
    filters_raw = raw.get("filters", {})
    llm_raw = raw.get("llm", {})
    tailoring_raw = raw.get("resume_tailoring", {})
    app_raw = raw.get("application", {})

    filters = FiltersConfig(
        min_salary=filters_raw.get("min_salary"),
        max_applications_per_run=filters_raw.get("max_applications_per_run", 30),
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
        local_url=llm_raw.get("local_url", "http://127.0.0.1:8000/v1"),
        local_model=llm_raw.get("local_model", "vllm-local"),
        local_max_tokens=llm_raw.get("local_max_tokens", 400),
        local_description_chars=llm_raw.get("local_description_chars", 1500),
        cloud_provider=llm_raw.get("cloud_provider", "anthropic"),
        cloud_api_key_env=llm_raw.get("cloud_api_key_env", "ANTHROPIC_API_KEY"),
        cloud_model=llm_raw.get("cloud_model", "claude-haiku-4-5-20251001"),
        cloud_base_url=llm_raw.get("cloud_base_url"),
        routing={**default_routing, **routing_raw},
    )

    searches = [_parse_search(s) for s in raw.get("searches", [])]
    # Backward compat: single top-level "search" key
    if not searches and "search" in raw:
        searches = [_parse_search(raw["search"])]

    return AppConfig(
        resume_path=Path(profile.get("resume_path", "resumes/base_resume.pdf")),
        name=profile.get("name", ""),
        current_title=profile.get("current_title", ""),
        current_company=profile.get("current_company", ""),
        current_level=profile.get("current_level", ""),
        location=profile.get("location", ""),
        searches=searches,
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


def _parse_search(raw: dict[str, Any]) -> SearchConfig:
    return SearchConfig(
        name=raw.get("name", "default"),
        label=raw.get("label", "Job Search"),
        titles=raw.get("titles", []),
        search_query_suffix=raw.get("search_query_suffix", ""),
        keywords=[k for k in raw.get("keywords", []) if k],
        keywords_required=raw.get("keywords_required", []),
        locations=raw.get("locations", ["Remote"]),
        remote_preference=raw.get("remote_preference", "remote"),
        experience_level=raw.get("experience_level", "senior"),
        exclude_keywords=raw.get("exclude_keywords", []),
        sources=raw.get("sources", ["indeed", "linkedin"]),
        require_title_match=raw.get("require_title_match", True),
        lever_companies=raw.get("lever_companies", []),
        greenhouse_companies=raw.get("greenhouse_companies", []),
        scoring_context=raw.get("scoring_context", ""),
        nyc_big_tech_companies=raw.get("nyc_big_tech_companies", []),
        top_n=raw.get("top_n", 2),
    )
