"""Format and display job proposals for user review."""

from __future__ import annotations

from rich.console import Console, Group
from rich.padding import Padding
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .job_search import JobListing
from .scorer import TAG_CT_HYBRID, TAG_NYC_BIG_TECH, TAG_NYC_COMMUTE, TAG_REMOTE


def print_proposals(
    jobs: list[JobListing],
    console: Console,
    search_label: str = "Job Proposals",
) -> None:
    """Print the top N job matches as rich formatted proposals."""
    console.rule(f"[bold green]{search_label}[/bold green]")
    console.print()

    if not jobs:
        console.print("[yellow]  No proposals for this search.[/yellow]")
        console.print()
        return

    for i, job in enumerate(jobs, start=1):
        _print_proposal(i, job, console)

    console.print(
        f"[dim]  Showing top {len(jobs)} match{'es' if len(jobs) != 1 else ''}."
        " Review and approve before applying.[/dim]"
    )
    console.print()


def _print_proposal(rank: int, job: JobListing, console: Console) -> None:
    score_pct = int(job.relevance_score * 100)
    score_color = "green" if score_pct >= 70 else ("yellow" if score_pct >= 50 else "red")

    # Build title line
    title_text = Text()
    title_text.append(f"#{rank}  ", style="bold dim")
    title_text.append(job.title, style="bold white")
    title_text.append("  at  ", style="dim")
    title_text.append(job.company, style="bold cyan")

    # Location badge(s)
    badge_line = Text()
    for tag in job.tags:
        if tag == TAG_REMOTE:
            badge_line.append(" [Remote] ", style="bold green on dark_green")
        elif tag == TAG_CT_HYBRID:
            badge_line.append(" [CT Hybrid] ", style="bold green on dark_green")
        elif tag == TAG_NYC_BIG_TECH:
            badge_line.append(" [NYC commute - Big Tech] ", style="bold yellow on dark_orange3")
        elif tag == TAG_NYC_COMMUTE:
            badge_line.append(" [NYC commute required] ", style="bold red on dark_red")
        else:
            badge_line.append(f" [{tag}] ", style="dim")

    # Metadata grid
    meta = Table.grid(padding=(0, 2))
    meta.add_column(style="dim", min_width=14)
    meta.add_column()
    meta.add_row("Location", job.location or "Not specified")
    meta.add_row("Salary", job.salary_range)
    meta.add_row("Source", job.source.capitalize())
    if job.posted_at:
        meta.add_row("Posted", job.posted_at.strftime("%b %d, %Y"))
    meta.add_row("Fit score", f"[{score_color}]{score_pct}%[/{score_color}]")

    # Body content
    body: list = [meta, Text("")]

    if job.score_reason:
        body.append(Text("Why it matches:", style="bold"))
        body.append(Text(f"  {job.score_reason}"))
        body.append(Text(""))

    if job.key_requirements:
        body.append(Text("Key requirements:", style="bold"))
        for req in job.key_requirements:
            body.append(Text(f"  - {req}"))
        body.append(Text(""))

    body.append(Text("Apply:", style="bold"))
    body.append(Text(f"  {job.url}"))

    panel_content = [Padding(title_text, (0, 0, 0, 0))]
    if badge_line.plain.strip():
        panel_content.append(badge_line)
    panel_content.append(Text(""))
    panel_content.extend(body)

    panel = Panel(
        Group(*panel_content),
        border_style=score_color,
        padding=(1, 2),
    )
    console.print(panel)
    console.print()
