"""Format and display job proposals for user review."""

from __future__ import annotations

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .job_search import JobListing


def print_proposals(jobs: list[JobListing], console: Console) -> None:
    """Print the top N job matches as rich formatted proposals."""
    if not jobs:
        console.print("[yellow]No proposals to show.[/yellow]")
        return

    console.rule("[bold green]Job Proposals[/bold green]")
    console.print()

    for i, job in enumerate(jobs, start=1):
        _print_proposal(i, job, console)

    console.rule()
    console.print(
        f"\n[dim]Showing top {len(jobs)} match{'es' if len(jobs) != 1 else ''}. "
        "Review and approve before applying.[/dim]"
    )


def _print_proposal(rank: int, job: JobListing, console: Console) -> None:
    score_pct = int(job.relevance_score * 100)
    score_color = "green" if score_pct >= 70 else ("yellow" if score_pct >= 50 else "red")

    title_line = Text()
    title_line.append(f"#{rank} ", style="bold dim")
    title_line.append(job.title, style="bold white")
    title_line.append(f"  @  ", style="dim")
    title_line.append(job.company, style="bold cyan")

    # Metadata table
    meta = Table.grid(padding=(0, 2))
    meta.add_column(style="dim", min_width=12)
    meta.add_column()

    meta.add_row("Location", job.location or "Not specified")
    meta.add_row("Salary", job.salary_range)
    meta.add_row("Source", job.source.capitalize())
    if job.posted_at:
        meta.add_row("Posted", job.posted_at.strftime("%b %d, %Y"))
    meta.add_row("Fit score", f"[{score_color}]{score_pct}%[/{score_color}]")

    body_lines: list[str | Text] = []

    if job.score_reason:
        body_lines.append(Text("Why it's a match:", style="bold"))
        body_lines.append(f"  {job.score_reason}")
        body_lines.append("")

    if job.key_requirements:
        body_lines.append(Text("Key requirements:", style="bold"))
        for req in job.key_requirements:
            body_lines.append(f"  • {req}")
        body_lines.append("")

    body_lines.append(Text("Apply:", style="bold"))
    body_lines.append(f"  [link={job.url}]{job.url}[/link]")

    # Render the panel
    from rich.columns import Columns
    from rich import box
    from rich.padding import Padding

    content = Text.assemble(title_line, "\n\n")

    panel_content: list = [Padding(title_line, (0, 0, 1, 0)), meta, Text("")]

    for line in body_lines:
        panel_content.append(line if isinstance(line, Text) else Text(line))

    from rich.console import Group
    panel = Panel(
        Group(*panel_content),
        border_style=score_color,
        padding=(1, 2),
    )
    console.print(panel)
    console.print()
