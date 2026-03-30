"""Job board querying and result parsing.

Primary source: python-jobspy (covers Indeed, LinkedIn, Glassdoor, ZipRecruiter, Google Jobs)
Secondary sources: Lever and Greenhouse hiring APIs (company-specific, requires slug list in config)
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterator

from .config import AppConfig

logger = logging.getLogger(__name__)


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
    salary_min: int | None = None
    salary_max: int | None = None
    tags: list[str] = field(default_factory=list)
    relevance_score: float = 0.0
    score_reason: str = ""
    key_requirements: list[str] = field(default_factory=list)

    @property
    def salary_range(self) -> str:
        if self.salary_min and self.salary_max:
            return f"${self.salary_min:,}–${self.salary_max:,}"
        if self.salary_min:
            return f"${self.salary_min:,}+"
        return "Not listed"


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def search_jobs(config: AppConfig) -> list[JobListing]:
    """Search all configured sources and return deduplicated listings."""
    listings: dict[str, JobListing] = {}

    # Primary: JobSpy
    for listing in _search_jobspy(config):
        listings[listing.id] = listing

    # Secondary: Lever
    for listing in _search_lever(config):
        if listing.id not in listings:
            listings[listing.id] = listing

    # Secondary: Greenhouse
    for listing in _search_greenhouse(config):
        if listing.id not in listings:
            listings[listing.id] = listing

    result = list(listings.values())
    logger.info("Total unique listings found: %d", len(result))
    return result


# ---------------------------------------------------------------------------
# JobSpy adapter
# ---------------------------------------------------------------------------

def _search_jobspy(config: AppConfig) -> Iterator[JobListing]:
    try:
        from jobspy import scrape_jobs  # type: ignore[import-untyped]
        import pandas as pd
    except ImportError:
        logger.error("python-jobspy not installed. Run: pip install python-jobspy")
        return

    site_name = _map_sources(config.search.sources)
    if not site_name:
        return

    # Search once per title to maximise signal; deduplicate downstream
    seen_urls: set[str] = set()
    for title in config.search.titles:
        for location in config.search.locations[:2]:  # cap to 2 locations per title
            try:
                logger.info("JobSpy: searching '%s' in '%s' on %s", title, location, site_name)
                df = scrape_jobs(
                    site_name=site_name,
                    search_term=title,
                    location=location if location.lower() != "remote" else None,
                    is_remote=location.lower() == "remote" or
                              config.search.remote_preference == "remote",
                    results_wanted=config.filters.results_per_search,
                    hours_old=config.filters.hours_old,
                    country_indeed="USA",
                    linkedin_fetch_description=True,
                    verbose=0,
                )
            except Exception as exc:
                logger.warning("JobSpy search failed for '%s'/'%s': %s", title, location, exc)
                continue

            if df is None or df.empty:
                continue

            for _, row in df.iterrows():
                url = _safe_str(row.get("job_url") or row.get("job_url_direct", ""))
                if not url or url in seen_urls:
                    continue

                # Apply exclude-keyword filter early
                desc = _safe_str(row.get("description", ""))
                job_title = _safe_str(row.get("title", ""))
                if _is_excluded(job_title + " " + desc, config.search.exclude_keywords):
                    continue

                seen_urls.add(url)
                listing_id = _make_id(url)

                yield JobListing(
                    id=listing_id,
                    title=job_title,
                    company=_safe_str(row.get("company", "Unknown")),
                    location=_safe_str(row.get("location", location)),
                    description=desc,
                    url=url,
                    source=_safe_str(row.get("site", "jobspy")),
                    posted_at=_parse_date(row.get("date_posted")),
                    salary_min=_safe_int(row.get("min_amount")),
                    salary_max=_safe_int(row.get("max_amount")),
                )


def _map_sources(sources: list[str]) -> list[str]:
    """Map config source names to jobspy site_name values."""
    mapping = {
        "indeed": "indeed",
        "linkedin": "linkedin",
        "glassdoor": "glassdoor",
        "zip_recruiter": "zip_recruiter",
        "ziprecruiter": "zip_recruiter",
        "google": "google",
    }
    return [mapping[s.lower()] for s in sources if s.lower() in mapping]


# ---------------------------------------------------------------------------
# Lever adapter
# ---------------------------------------------------------------------------

def _search_lever(config: AppConfig) -> Iterator[JobListing]:
    companies = config.search.lever_companies
    if not companies:
        return

    import httpx

    for company in companies:
        url = f"https://api.lever.co/v0/postings/{company}?mode=json"
        try:
            resp = httpx.get(url, timeout=10.0)
            resp.raise_for_status()
            postings: list[dict] = resp.json()
        except Exception as exc:
            logger.warning("Lever fetch failed for %s: %s", company, exc)
            continue

        for post in postings:
            title = post.get("text", "")
            apply_url = post.get("hostedUrl", "")
            if not apply_url:
                continue
            if not _title_matches(title, config.search.titles):
                continue

            desc_parts = post.get("descriptionPlain", "") or post.get("description", "")
            if _is_excluded(title + " " + desc_parts, config.search.exclude_keywords):
                continue

            loc_raw = post.get("categories", {}).get("location", "")
            yield JobListing(
                id=_make_id(apply_url),
                title=title,
                company=company.replace("-", " ").title(),
                location=loc_raw or "See listing",
                description=desc_parts,
                url=apply_url,
                source="lever",
                posted_at=_from_epoch_ms(post.get("createdAt")),
            )


# ---------------------------------------------------------------------------
# Greenhouse adapter
# ---------------------------------------------------------------------------

def _search_greenhouse(config: AppConfig) -> Iterator[JobListing]:
    companies = config.search.greenhouse_companies
    if not companies:
        return

    import httpx

    for company in companies:
        url = f"https://boards-api.greenhouse.io/v1/boards/{company}/jobs"
        try:
            resp = httpx.get(url, timeout=10.0)
            resp.raise_for_status()
            data = resp.json()
            jobs: list[dict] = data.get("jobs", [])
        except Exception as exc:
            logger.warning("Greenhouse fetch failed for %s: %s", company, exc)
            continue

        for job in jobs:
            title = job.get("title", "")
            apply_url = job.get("absolute_url", "")
            if not apply_url:
                continue
            if not _title_matches(title, config.search.titles):
                continue

            location = (job.get("location") or {}).get("name", "")
            if _is_excluded(title + " " + location, config.search.exclude_keywords):
                continue

            yield JobListing(
                id=_make_id(apply_url),
                title=title,
                company=company.replace("-", " ").title(),
                location=location or "See listing",
                description="",
                url=apply_url,
                source="greenhouse",
                posted_at=_parse_date(job.get("updated_at")),
            )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_id(url: str) -> str:
    return hashlib.sha1(url.encode()).hexdigest()[:16]


def _safe_str(val: object) -> str:
    import pandas as pd
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return ""
    return str(val).strip()


def _safe_int(val: object) -> int | None:
    try:
        import pandas as pd
        if val is None or (isinstance(val, float) and pd.isna(val)):
            return None
        return int(float(str(val)))
    except (ValueError, TypeError):
        return None


def _parse_date(val: object) -> datetime | None:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val
    try:
        import pandas as pd
        ts = pd.Timestamp(val)
        return ts.to_pydatetime() if not pd.isnull(ts) else None
    except Exception:
        return None


def _from_epoch_ms(val: object) -> datetime | None:
    if val is None:
        return None
    try:
        return datetime.fromtimestamp(int(val) / 1000)
    except Exception:
        return None


def _is_excluded(text: str, exclude_keywords: list[str]) -> bool:
    text_lower = text.lower()
    return any(kw.lower() in text_lower for kw in exclude_keywords if kw)


def _title_matches(title: str, target_titles: list[str]) -> bool:
    title_lower = title.lower()
    return any(t.lower() in title_lower for t in target_titles)
