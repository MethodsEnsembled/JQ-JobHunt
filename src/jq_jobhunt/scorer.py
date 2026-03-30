"""Job scoring and ranking.

Primary: LLM-based scoring via the LLM router (cloud by default).
Fallback: Keyword/heuristic scoring if LLM is unavailable or fails.
"""

from __future__ import annotations

import json
import logging
import re

from .config import AppConfig
from .job_search import JobListing
from .llm_router import LLMRouter

logger = logging.getLogger(__name__)

_SCORE_PROMPT_SYSTEM = """\
You are a job-match evaluator for a product/program management professional.
Evaluate each job posting and return ONLY valid JSON — no prose, no markdown.
"""

_SCORE_PROMPT_TEMPLATE = """\
Profile:
- Target roles: {titles}
- Experience level: {experience_level}
- Location preferences: {locations}
- Remote preference: {remote_preference}
- Keywords of interest: {keywords}

Job Posting:
Title: {title}
Company: {company}
Location: {location}
Description (first 2000 chars):
{description}

Score this job's fit for the profile on a scale of 1–10 and respond ONLY with this JSON:
{{"score": <int 1-10>, "reason": "<1–2 sentence explanation>", "key_requirements": ["<req1>", "<req2>", "<req3>"]}}
"""


def rank_jobs(listings: list[JobListing], config: AppConfig) -> list[JobListing]:
    """Score every listing and return them sorted descending by relevance_score."""
    router = LLMRouter(config.llm)
    use_llm = router.cloud_available() or router.local_available()

    if not use_llm:
        logger.warning(
            "No LLM provider available (set %s env var for cloud). "
            "Falling back to keyword scoring.",
            config.llm.cloud_api_key_env,
        )

    for listing in listings:
        try:
            if use_llm:
                _score_with_llm(listing, config, router)
            else:
                _score_with_keywords(listing, config)
        except Exception as exc:
            logger.warning("Scoring failed for '%s': %s. Using keyword fallback.", listing.title, exc)
            _score_with_keywords(listing, config)

    listings.sort(key=lambda j: j.relevance_score, reverse=True)
    return listings


# ---------------------------------------------------------------------------
# LLM scoring
# ---------------------------------------------------------------------------

def _score_with_llm(listing: JobListing, config: AppConfig, router: LLMRouter) -> None:
    sc = config.search
    prompt = _SCORE_PROMPT_TEMPLATE.format(
        titles=", ".join(sc.titles),
        experience_level=sc.experience_level,
        locations=", ".join(sc.locations),
        remote_preference=sc.remote_preference,
        keywords=", ".join(sc.keywords) if sc.keywords else "none",
        title=listing.title,
        company=listing.company,
        location=listing.location,
        description=listing.description[:2000] if listing.description else "(no description)",
    )

    messages = [
        {"role": "system", "content": _SCORE_PROMPT_SYSTEM},
        {"role": "user", "content": prompt},
    ]

    raw = router.complete("scoring", messages, max_tokens=256, temperature=0.0)
    data = _parse_json(raw)
    if data is None:
        raise ValueError(f"LLM returned non-JSON: {raw[:200]}")

    score_int = int(data.get("score", 5))
    listing.relevance_score = round(score_int / 10.0, 2)
    listing.score_reason = data.get("reason", "")
    reqs = data.get("key_requirements", [])
    listing.key_requirements = [str(r) for r in reqs[:3]]


def _parse_json(text: str) -> dict | None:
    """Extract JSON from LLM output that may have surrounding text."""
    # Try direct parse first
    try:
        return json.loads(text.strip())
    except json.JSONDecodeError:
        pass
    # Find first {...} block
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group())
        except json.JSONDecodeError:
            pass
    return None


# ---------------------------------------------------------------------------
# Keyword fallback scoring
# ---------------------------------------------------------------------------

_TITLE_SCORES: dict[str, float] = {
    "senior product manager": 1.0,
    "principal product manager": 1.0,
    "senior program manager": 1.0,
    "technical program manager": 0.95,
    "senior technical program manager": 1.0,
    "product manager": 0.85,
    "program manager": 0.80,
    "group product manager": 0.90,
    "director of product": 0.75,
    "vp of product": 0.65,
    "associate product manager": 0.4,
}


def _score_with_keywords(listing: JobListing, config: AppConfig) -> None:
    title_lower = listing.title.lower()
    text_lower = (listing.title + " " + listing.description).lower()

    # 1. Title match
    title_score = 0.3  # default if no match
    for pattern, s in _TITLE_SCORES.items():
        if pattern in title_lower:
            title_score = s
            break
    # Partial match on any target title
    if title_score == 0.3:
        for t in config.search.titles:
            if t.lower() in title_lower:
                title_score = 0.6
                break

    # 2. Keyword boost (up to +0.15)
    kw_hits = sum(1 for kw in config.search.keywords if kw and kw.lower() in text_lower)
    kw_score = min(kw_hits * 0.05, 0.15)

    # 3. Location/remote bonus
    loc_score = 0.0
    loc_lower = listing.location.lower()
    if "remote" in loc_lower or config.search.remote_preference == "remote":
        loc_score = 0.1
    elif any(l.lower() in loc_lower for l in config.search.locations):
        loc_score = 0.05

    # 4. Exclude keywords → disqualify
    full_text = listing.title + " " + listing.description
    for kw in config.search.exclude_keywords:
        if kw and kw.lower() in full_text.lower():
            listing.relevance_score = 0.0
            listing.score_reason = f"Excluded: contains '{kw}'"
            return

    raw = title_score + kw_score + loc_score
    listing.relevance_score = round(min(raw, 1.0), 2)
    listing.score_reason = (
        f"Keyword match: title_score={title_score:.2f}, "
        f"keyword_hits={kw_hits}, location_bonus={loc_score:.2f}"
    )
    listing.key_requirements = []
