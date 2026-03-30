"""Resume customization per job description."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .config import AppConfig
from .job_search import JobListing


@dataclass
class TailoredResume:
    listing: JobListing
    source_path: Path
    output_path: Path
    changes_summary: str  # human-readable summary of what was changed and why
    diff: str             # structured diff for review


def tailor_resume(
    listing: JobListing,
    base_resume_path: Path,
    config: AppConfig,
) -> TailoredResume:
    """Generate a tailored resume for a specific job listing.

    Reads the base resume, calls LLM to identify and apply targeted
    changes, and writes the result to a per-listing output path.

    The returned TailoredResume includes a human-readable summary and
    diff so the user can review before approving.
    """
    # TODO: implement LLM-driven tailoring
    raise NotImplementedError("resume tailoring not yet implemented")
