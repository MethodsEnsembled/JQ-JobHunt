"""Job scoring and ranking.

Primary: LLM-based scoring via the LLM router (local vLLM by default).
Fallback: Keyword/heuristic scoring if LLM is unavailable or fails.

Context limits: job descriptions are truncated to config.llm.local_description_chars
before sending to local vLLM (default 3000 chars / ~750 tokens on a 32k-ctx server).

Post-scoring: NYC location flagging — remote/CT-hybrid get a boost,
NYC roles get tagged and lightly penalized (unless they're big-tech).
"""

from __future__ import annotations

import json
import logging
import re

from .config import AppConfig, SearchConfig
from .job_search import JobListing
from .llm_router import LLMRouter

logger = logging.getLogger(__name__)

# Tags applied to listings
TAG_NYC_COMMUTE = "NYC commute required"
TAG_NYC_BIG_TECH = "NYC commute \u2014 Big Tech"
TAG_REMOTE = "Remote"
TAG_CT_HYBRID = "CT hybrid"

_SCORE_PROMPT_SYSTEM = """\
You are a job-match evaluator. Evaluate the job posting against the candidate profile
and return ONLY valid JSON — no prose, no markdown.
"""

_SCORE_PROMPT_TEMPLATE = """\
Candidate profile and search context:
{scoring_context}

Job Posting:
Title: {title}
Company: {company}
Location: {location}
Description (first 2000 chars):
{description}

Score this job's fit on a scale of 1-10 and respond ONLY with this JSON:
{{"score": <int 1-10>, "reason": "<1-2 sentence explanation>", "key_requirements": ["<req1>", "<req2>", "<req3>"]}}
"""


def rank_jobs(
    listings: list[JobListing],
    config: AppConfig,
    search: SearchConfig,
) -> list[JobListing]:
    """Score every listing, apply location tags/adjustments, and sort descending."""
    router = LLMRouter(config.llm)
    # For scoring tasks, check whether the routed provider is actually reachable
    scoring_provider = router.get_provider("scoring")
    if scoring_provider == "local":
        use_llm = router.local_available()
        if not use_llm:
            logger.warning(
                "Local vLLM not reachable at %s. Falling back to keyword scoring.",
                config.llm.local_url,
            )
    else:
        use_llm = router.cloud_available()
        if not use_llm:
            logger.warning(
                "No LLM provider available (set %s). Falling back to keyword scoring.",
                config.llm.cloud_api_key_env,
            )

    desc_char_limit = config.llm.local_description_chars

    for listing in listings:
        try:
            if use_llm:
                _score_with_llm(listing, search, router, desc_char_limit)
            else:
                _score_with_keywords(listing, search)
        except Exception as exc:
            logger.warning(
                "Scoring failed for '%s' @ %s: %s. Using keyword fallback.",
                listing.title, listing.company, exc,
            )
            _score_with_keywords(listing, search)

        _apply_location_tags(listing, search)

    listings.sort(key=lambda j: j.relevance_score, reverse=True)
    return listings


# ---------------------------------------------------------------------------
# LLM scoring
# ---------------------------------------------------------------------------

def _score_with_llm(
    listing: JobListing,
    search: SearchConfig,
    router: LLMRouter,
    desc_char_limit: int = 3000,
) -> None:
    context = search.scoring_context or (
        f"Target roles: {', '.join(search.titles)}. "
        f"Preferred locations: {', '.join(search.locations)}. "
        f"Experience level: {search.experience_level}."
    )

    desc = listing.description[:desc_char_limit] if listing.description else "(no description)"

    prompt = _SCORE_PROMPT_TEMPLATE.format(
        scoring_context=context.strip(),
        title=listing.title,
        company=listing.company,
        location=listing.location,
        description=desc,
    )

    messages = [
        {"role": "system", "content": _SCORE_PROMPT_SYSTEM},
        {"role": "user", "content": prompt},
    ]

    # Let the router use its own max_tokens default (local_max_tokens from config)
    raw = router.complete("scoring", messages, temperature=0.0)
    data = _parse_json(raw)
    if data is None:
        raise ValueError(f"LLM returned non-JSON: {raw[:300]}")

    score_int = max(1, min(10, int(data.get("score", 5))))
    listing.relevance_score = round(score_int / 10.0, 2)
    listing.score_reason = data.get("reason", "")
    reqs = data.get("key_requirements", [])
    listing.key_requirements = [str(r) for r in reqs[:3]]


def _parse_json(text: str) -> dict | None:
    try:
        return json.loads(text.strip())
    except json.JSONDecodeError:
        pass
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
    "ai product manager": 1.0,
    "senior ai product manager": 1.0,
    "senior product manager": 0.95,
    "principal product manager": 0.95,
    "technical product manager": 0.90,
    "senior technical program manager": 0.90,
    "technical program manager": 0.85,
    "senior program manager": 0.80,
    "director of product management": 0.75,
    "director of product": 0.70,
    "product manager": 0.70,
    "program manager": 0.65,
    "group product manager": 0.85,
    "vp of product": 0.55,
    "associate product manager": 0.30,
    # Library titles
    "digital services manager": 0.80,
    "technology director": 0.75,
    "head of innovation": 0.75,
    "library director": 0.70,
    "digital initiatives": 0.70,
    "it director": 0.60,
}


def _score_with_keywords(listing: JobListing, search: SearchConfig) -> None:
    title_lower = listing.title.lower()
    text_lower = (listing.title + " " + listing.description).lower()

    # Disqualify on exclude keywords
    for kw in search.exclude_keywords:
        if kw and kw.lower() in text_lower:
            listing.relevance_score = 0.0
            listing.score_reason = f"Excluded: contains '{kw}'"
            return

    # Title match score
    title_score = 0.40  # default: some match
    for pattern, s in _TITLE_SCORES.items():
        if pattern in title_lower:
            title_score = s
            break
    if title_score == 0.40:
        for t in search.titles:
            if t.lower() in title_lower:
                title_score = 0.60
                break

    # Keyword boost (up to +0.15)
    kw_hits = sum(1 for kw in search.keywords if kw and kw.lower() in text_lower)
    kw_score = min(kw_hits * 0.05, 0.15)

    # Location bonus
    loc_score = 0.0
    loc_lower = listing.location.lower()
    if "remote" in loc_lower or search.remote_preference == "remote":
        loc_score = 0.10
    elif any(loc.lower() in loc_lower for loc in search.locations if loc.lower() != "remote"):
        loc_score = 0.05

    raw = title_score + kw_score + loc_score
    listing.relevance_score = round(min(raw, 1.0), 2)
    listing.score_reason = (
        f"Keyword match: title={title_score:.2f}, "
        f"keyword_hits={kw_hits}, location_bonus={loc_score:.2f}"
    )
    listing.key_requirements = []


# ---------------------------------------------------------------------------
# Location tag + score adjustment
# ---------------------------------------------------------------------------

_NYC_PATTERNS = [
    "new york, ny", "new york city", "nyc", "manhattan", "brooklyn",
    "queens", "bronx", "staten island", "new york,", ", ny ",
]
_CT_FAIRFIELD_PATTERNS = [
    "stamford", "norwalk", "westport", "greenwich", "bridgeport",
    "fairfield", "darien", "new canaan", "wilton", "ridgefield",
]


def _apply_location_tags(listing: JobListing, search: SearchConfig) -> None:
    loc_lower = listing.location.lower()

    if "remote" in loc_lower:
        listing.tags.append(TAG_REMOTE)
        listing.relevance_score = min(listing.relevance_score + 0.05, 1.0)
        return

    if any(p in loc_lower for p in _CT_FAIRFIELD_PATTERNS):
        listing.tags.append(TAG_CT_HYBRID)
        return

    if any(p in loc_lower for p in _NYC_PATTERNS):
        company_lower = listing.company.lower()
        is_big_tech = any(
            bt.lower() in company_lower
            for bt in search.nyc_big_tech_companies
        )
        if is_big_tech:
            listing.tags.append(TAG_NYC_BIG_TECH)
            # No score penalty — premium match despite commute
        else:
            listing.tags.append(TAG_NYC_COMMUTE)
            listing.relevance_score = max(0.0, round(listing.relevance_score - 0.10, 2))
