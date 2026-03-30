"""Application pipeline state and human-in-the-loop approval workflow."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from .job_search import JobListing
from .resume_tailor import TailoredResume


class ApplicationStatus(str, Enum):
    DISCOVERED = "discovered"       # found by job search, not yet reviewed
    SHORTLISTED = "shortlisted"     # passed filters, pending human approval
    APPROVED = "approved"           # human approved, ready to apply
    APPLIED = "applied"             # application submitted
    REJECTED_BY_USER = "rejected"   # human decided to skip
    WITHDRAWN = "withdrawn"         # applied but later withdrawn


@dataclass
class Application:
    listing: JobListing
    status: ApplicationStatus = ApplicationStatus.DISCOVERED
    tailored_resume: TailoredResume | None = None
    notes: str = ""
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)


class ApplicationManager:
    """Manages the full application pipeline.

    Responsibilities:
    - Persist application state across runs
    - Surface pending approvals to the user
    - Gate submission behind explicit human approval
    - Track applied/rejected/withdrawn status
    """

    def __init__(self, state_path: str = "applications/state.json") -> None:
        self.state_path = state_path
        self._applications: dict[str, Application] = {}
        # TODO: load persisted state on init

    def add(self, listing: JobListing) -> Application:
        """Add a newly discovered listing to the pipeline."""
        # TODO: implement
        raise NotImplementedError

    def get_pending_approvals(self) -> list[Application]:
        """Return shortlisted applications awaiting human review."""
        return [
            a for a in self._applications.values()
            if a.status == ApplicationStatus.SHORTLISTED
        ]

    def approve(self, application_id: str) -> Application:
        """Mark an application as approved by the user."""
        # TODO: implement — must validate human confirmed, never auto-approve
        raise NotImplementedError

    def reject(self, application_id: str, reason: str = "") -> Application:
        """Mark an application as rejected by the user."""
        # TODO: implement
        raise NotImplementedError

    def submit(self, application_id: str) -> Application:
        """Submit an approved application.

        Raises:
            ValueError: if application is not in APPROVED status.
        """
        app = self._applications.get(application_id)
        if app is None:
            raise KeyError(f"unknown application: {application_id}")
        if app.status != ApplicationStatus.APPROVED:
            raise ValueError(
                f"cannot submit application in status {app.status!r} — must be APPROVED"
            )
        # TODO: implement submission logic
        raise NotImplementedError

    def save(self) -> None:
        """Persist current state to disk."""
        # TODO: implement JSON serialization
        raise NotImplementedError

    def load(self) -> None:
        """Load persisted state from disk."""
        # TODO: implement JSON deserialization
        raise NotImplementedError
