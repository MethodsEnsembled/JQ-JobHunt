"""Entry point for `python -m jq_jobhunt` and the `jq-jobhunt` CLI."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from rich.console import Console

console = Console()


def main() -> None:
    logging.basicConfig(
        level=logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )

    console.print("[bold blue]JQ-JobHunt v0[/bold blue] — Job Search & Proposal Engine")
    console.print()

    config_path = _find_config()
    if config_path is None:
        console.print(
            "[red]Error:[/red] config.yaml not found. "
            "Expected in the project root directory."
        )
        sys.exit(1)

    console.print(f"Config: [cyan]{config_path.resolve()}[/cyan]")

    from .config import load_config
    config = load_config(config_path)

    if config.current_title or config.current_company:
        console.print(
            f"Profile: [cyan]{config.current_title}[/cyan]"
            + (f" @ [cyan]{config.current_company}[/cyan]" if config.current_company else "")
            + (f" ({config.current_level})" if config.current_level else "")
            + (f" — [dim]{config.location}[/dim]" if config.location else "")
        )

    # LLM status
    from .llm_router import LLMRouter
    router = LLMRouter(config.llm)
    local_ok = router.local_available()
    cloud_ok = router.cloud_available()
    scoring_provider = router.get_provider("scoring")

    status_str = router.status()
    if local_ok or cloud_ok:
        console.print(f"LLM: [green]{status_str}[/green]")
    else:
        console.print(f"LLM: [yellow]{status_str}[/yellow]")

    # Show routing for key tasks
    routing_display = ", ".join(
        f"{task}→[cyan]{prov}[/cyan]"
        for task, prov in config.llm.routing.items()
        if task in ("scoring", "resume_tailoring")
    )
    console.print(f"Routing: {routing_display}")

    if scoring_provider == "local" and not local_ok:
        console.print(
            f"  [yellow]Warning:[/yellow] scoring is routed to local but "
            f"[bold]{config.llm.local_url}[/bold] is not reachable — keyword fallback active"
        )
    elif scoring_provider == "cloud" and not cloud_ok:
        console.print(
            f"  [yellow]Warning:[/yellow] scoring is routed to cloud but "
            f"[bold]{config.llm.cloud_api_key_env}[/bold] is not set — keyword fallback active"
        )

    if not config.searches:
        console.print("[red]Error:[/red] No searches defined in config.yaml.")
        sys.exit(1)

    console.print(
        f"\nRunning [bold]{len(config.searches)}[/bold] search"
        f"{'es' if len(config.searches) != 1 else ''}:"
    )
    for s in config.searches:
        console.print(f"  [dim]-[/dim] [cyan]{s.label}[/cyan] ({len(s.titles)} titles)")
    console.print()

    # Run each search independently
    from .job_search import search_jobs
    from .scorer import rank_jobs
    from .proposals import print_proposals

    for search in config.searches:
        console.rule(f"[bold]{search.label}[/bold]")
        console.print(
            f"  Titles:    [cyan]{', '.join(search.titles[:4])}"
            f"{'...' if len(search.titles) > 4 else ''}[/cyan]"
        )
        console.print(f"  Locations: [cyan]{', '.join(search.locations[:4])}[/cyan]")
        console.print(f"  Sources:   [cyan]{', '.join(search.sources)}[/cyan]")
        console.print()

        with console.status(f"[bold]Scraping job boards for '{search.label}'...[/bold]"):
            listings = search_jobs(config, search)

        if not listings:
            console.print(
                "  [yellow]No listings found.[/yellow] "
                "Try broadening titles or hours_old in config.yaml."
            )
            console.print()
            continue

        console.print(f"  Found [green]{len(listings)}[/green] listings. Scoring...")

        with console.status("[bold]Scoring and ranking...[/bold]"):
            ranked = rank_jobs(listings, config, search)

        # Apply per-run cap then take top_n
        cap = config.filters.max_applications_per_run
        ranked = ranked[:cap]
        top_n = ranked[:search.top_n]

        print_proposals(top_n, console, search_label=f"Top Picks — {search.label}")


def _find_config() -> Path | None:
    p = Path("config.yaml")
    if p.exists():
        return p
    for parent in Path.cwd().parents[:4]:
        p = parent / "config.yaml"
        if p.exists():
            return p
    here = Path(__file__).parent
    for candidate in [here / "../../config.yaml", here / "../../../config.yaml"]:
        resolved = candidate.resolve()
        if resolved.exists():
            return resolved
    return None


if __name__ == "__main__":
    main()
