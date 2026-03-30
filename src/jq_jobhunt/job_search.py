"""Job board querying and result parsing."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterator

from .config import AppConfig


@dataclass
class JobListing:
    id: str
    title: str
    company: str
    location: str
    description: str
    url: str
    source: str
    posted_at: datetime | None = None
    salary_range: tuple[int, int] | None = None
    tags: list[str] = field(default_factory=list)
    # Score assigned during filtering (0.0–1.0)
    relevance_score: float = 0.0


def search_jobs(config: AppConfig) -> Iterator[JobListing]:
    """Query configured job boards and yield matching listings.

    Applies title/keyword/location filters from config before yielding.
    Does not apply LLM scoring — that happens downstream.
    """
    # TODO: implement per-source adapters (LinkedIn, Indeed, etc.)
    raise NotImplementedError("job search not yet implemented")


def score_listing(listing: JobListing, config: AppConfig) -> float:
    """Score a listing's relevance against the user profile (0.0–1.0).

    Uses keyword overlap and LLM-assisted requirement parsing.
    """
    # TODO: implement scoring logic
    raise NotImplementedError("listing scoring not yet implemented")
