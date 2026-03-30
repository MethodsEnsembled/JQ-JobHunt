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

    # Locate config.yaml: try CWD first, then the repo root relative to this file
    config_path = _find_config()
    if config_path is None:
        console.print(
            "[red]Error:[/red] config.yaml not found. "
            "Expected in the project root directory."
        )
        sys.exit(1)

    console.print(f"Config: [cyan]{config_path.resolve()}[/cyan]")

    # Load config
    from .config import load_config
    config = load_config(config_path)

    # Report LLM status
    from .llm_router import LLMRouter
    router = LLMRouter(config.llm)
    cloud_ok = router.cloud_available()
    local_ok = router.local_available()

    if cloud_ok:
        console.print(
            f"LLM: [green]cloud[/green] ({config.llm.cloud_provider} / {config.llm.cloud_model})"
        )
    elif local_ok:
        console.print(f"LLM: [green]local vLLM[/green] ({config.llm.local_url})")
    else:
        console.print(
            f"LLM: [yellow]unavailable[/yellow] "
            f"(set [bold]{config.llm.cloud_api_key_env}[/bold] env var for cloud scoring) "
            "— using keyword fallback"
        )

    console.print()
    console.print(
        f"Searching: [cyan]{', '.join(config.search.titles)}[/cyan]"
    )
    console.print(
        f"Locations: [cyan]{', '.join(config.search.locations)}[/cyan]"
    )
    console.print(
        f"Sources:   [cyan]{', '.join(config.search.sources)}[/cyan]"
    )
    console.print()

    # Search
    from .job_search import search_jobs
    with console.status("[bold]Scraping job boards (this takes ~30–60 s)...[/bold]"):
        listings = search_jobs(config)

    if not listings:
        console.print(
            "[yellow]No listings found.[/yellow] "
            "Try broadening titles, locations, or hours_old in config.yaml."
        )
        sys.exit(0)

    console.print(f"Found [green]{len(listings)}[/green] listings.")

    # Score & rank
    with console.status("[bold]Scoring and ranking...[/bold]"):
        from .scorer import rank_jobs
        ranked = rank_jobs(listings, config)

    # Cap to max_applications_per_run, then show top 2
    cap = config.filters.max_applications_per_run
    ranked = ranked[:cap]
    top_2 = ranked[:2]

    # Display proposals
    from .proposals import print_proposals
    print_proposals(top_2, console)


def _find_config() -> Path | None:
    # 1. CWD
    p = Path("config.yaml")
    if p.exists():
        return p
    # 2. Parent directories (up to 4 levels, handles running from src/ etc.)
    for parent in Path.cwd().parents[:4]:
        p = parent / "config.yaml"
        if p.exists():
            return p
    # 3. Same directory as this file (repo root when installed as package)
    here = Path(__file__).parent
    for candidate in [here / "../../config.yaml", here / "../../../config.yaml"]:
        resolved = candidate.resolve()
        if resolved.exists():
            return resolved
    return None


if __name__ == "__main__":
    main()
