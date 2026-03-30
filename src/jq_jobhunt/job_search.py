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

from .config import AppConfig, SearchConfig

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

    def has_tag(self, tag: str) -> bool:
        return tag in self.tags


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def search_jobs(config: AppConfig, search: SearchConfig) -> list[JobListing]:
    """Search all configured sources for a single SearchConfig and return deduplicated listings."""
    listings: dict[str, JobListing] = {}

    for listing in _search_jobspy(config, search):
        listings[listing.id] = listing

    for listing in _search_lever(search):
        if listing.id not in listings:
            listings[listing.id] = listing

    for listing in _search_greenhouse(search):
        if listing.id not in listings:
            listings[listing.id] = listing

    result = list(listings.values())
    logger.info("[%s] Total unique listings: %d", search.name, len(result))
    return result


# ---------------------------------------------------------------------------
# JobSpy adapter
# ---------------------------------------------------------------------------

def _search_jobspy(config: AppConfig, search: SearchConfig) -> Iterator[JobListing]:
    try:
        from jobspy import scrape_jobs  # type: ignore[import-untyped]
    except ImportError:
        logger.error("python-jobspy not installed. Run: pip install python-jobspy")
        return

    site_name = _map_sources(search.sources)
    if not site_name:
        return

    seen_urls: set[str] = set()

    for title in search.titles:
        query = f"{title} {search.search_query_suffix}".strip()
        for location in search.locations[:2]:  # cap to first 2 locations per title
            try:
                logger.info(
                    "[%s] JobSpy: '%s' in '%s' on %s",
                    search.name, query, location, site_name,
                )
                df = scrape_jobs(
                    site_name=site_name,
                    search_term=query,
                    location=location if location.lower() != "remote" else None,
                    is_remote=(
                        location.lower() == "remote"
                        or search.remote_preference == "remote"
                    ),
                    results_wanted=config.filters.results_per_search,
                    hours_old=config.filters.hours_old,
                    country_indeed="USA",
                    linkedin_fetch_description=True,
                    verbose=0,
                )
            except Exception as exc:
                logger.warning(
                    "[%s] JobSpy failed for '%s'/'%s': %s",
                    search.name, query, location, exc,
                )
                continue

            if df is None or df.empty:
                continue

            for _, row in df.iterrows():
                url = _safe_str(row.get("job_url") or row.get("job_url_direct", ""))
                if not url or url in seen_urls:
                    continue

                job_title = _safe_str(row.get("title", ""))
                desc = _safe_str(row.get("description", ""))

                # Title match filter (skipped if require_title_match=False)
                if search.require_title_match and not _title_matches(job_title, search.titles):
                    continue

                # Exclude keyword filter
                if _is_excluded(job_title + " " + desc, search.exclude_keywords):
                    continue

                # Required keywords filter (at least one must appear)
                if search.keywords_required and not _has_required_keyword(
                    job_title + " " + desc, search.keywords_required
                ):
                    continue

                seen_urls.add(url)
                yield JobListing(
                    id=_make_id(url),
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

def _search_lever(search: SearchConfig) -> Iterator[JobListing]:
    if not search.lever_companies:
        return
    import httpx

    for company in search.lever_companies:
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
            if search.require_title_match and not _title_matches(title, search.titles):
                continue

            desc = post.get("descriptionPlain", "") or post.get("description", "")
            if _is_excluded(title + " " + desc, search.exclude_keywords):
                continue
            if search.keywords_required and not _has_required_keyword(
                title + " " + desc, search.keywords_required
            ):
                continue

            loc_raw = post.get("categories", {}).get("location", "")
            yield JobListing(
                id=_make_id(apply_url),
                title=title,
                company=company.replace("-", " ").title(),
                location=loc_raw or "See listing",
                description=desc,
                url=apply_url,
                source="lever",
                posted_at=_from_epoch_ms(post.get("createdAt")),
            )


# ---------------------------------------------------------------------------
# Greenhouse adapter
# ---------------------------------------------------------------------------

def _search_greenhouse(search: SearchConfig) -> Iterator[JobListing]:
    if not search.greenhouse_companies:
        return
    import httpx

    for company in search.greenhouse_companies:
        url = f"https://boards-api.greenhouse.io/v1/boards/{company}/jobs"
        try:
            resp = httpx.get(url, timeout=10.0)
            resp.raise_for_status()
            jobs: list[dict] = resp.json().get("jobs", [])
        except Exception as exc:
            logger.warning("Greenhouse fetch failed for %s: %s", company, exc)
            continue

        for job in jobs:
            title = job.get("title", "")
            apply_url = job.get("absolute_url", "")
            if not apply_url:
                continue
            if search.require_title_match and not _title_matches(title, search.titles):
                continue

            location = (job.get("location") or {}).get("name", "")
            if _is_excluded(title + " " + location, search.exclude_keywords):
                continue
            if search.keywords_required and not _has_required_keyword(
                title + " " + location, search.keywords_required
            ):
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
    try:
        import pandas as pd
        if val is None or (isinstance(val, float) and pd.isna(val)):
            return ""
    except Exception:
        pass
    if val is None:
        return ""
    return str(val).strip()


def _safe_int(val: object) -> int | None:
    try:
        import pandas as pd
        if val is None or (isinstance(val, float) and pd.isna(val)):
            return None
    except Exception:
        pass
    try:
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


def _has_required_keyword(text: str, required: list[str]) -> bool:
    text_lower = text.lower()
    return any(kw.lower() in text_lower for kw in required if kw)
