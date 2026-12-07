from __future__ import annotations

import asyncio
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from .availability import CheckResult, Status, check_domains
from .config import PROVIDERS, Settings, parse_tlds
from .llm import LLMUnavailable
from .pipeline import SearchResult, find_domains

app = typer.Typer(
    add_completion=False,
    help="Describe your project, get domain names that aren't taken yet.",
)
console = Console()

_STATUS_MARKUP = {
    Status.AVAILABLE: "[green]available[/]",
    Status.LIKELY_AVAILABLE: "[yellow]likely available[/]",
    Status.TAKEN: "[red]taken[/]",
    Status.UNKNOWN: "[dim]unknown[/]",
}


@app.command(help="Suggest available domain names from a project description.")
def suggest(
    description: str = typer.Argument(..., help="What is your project about?"),
    count: int = typer.Option(10, "--count", "-n", help="How many available domains to find."),
    tlds: str | None = typer.Option(None, "--tlds", "-t", help="Comma list, e.g. com,io,app"),
    provider: str | None = typer.Option(None, "--provider", "-p", help=" | ".join(PROVIDERS)),
    model: str | None = typer.Option(None, "--model", "-m"),
    base_url: str | None = typer.Option(None, "--base-url"),
    style: str = typer.Option("", "--style", "-s", help="e.g. 'playful', 'short invented words'"),
    rounds: int = typer.Option(4, "--rounds", help="Max generate/check rounds."),
    as_json: bool = typer.Option(False, "--json", help="Print JSON instead of a table."),
) -> None:
    settings = _settings(provider, model, base_url, tlds)
    try:
        if as_json:
            result = asyncio.run(find_domains(description, settings, count, rounds, style=style))
            print(_as_json(result, count))
            return
        with console.status("Searching...") as status:
            result = asyncio.run(
                find_domains(
                    description, settings, count, rounds, style=style, on_progress=status.update
                )
            )
    except LLMUnavailable as error:
        console.print(f"[red]LLM error:[/] {error} (use --provider none for rule-based mode)")
        raise typer.Exit(1)
    _print_suggestions(result, count, len(settings.tlds))


@app.command(help="Check availability of specific domains.")
def check(
    domains: list[str] = typer.Argument(..., help="Domains to check, e.g. foo.com bar.io"),
) -> None:
    table = Table()
    table.add_column("Domain", style="bold")
    table.add_column("Status")
    table.add_column("Via", style="dim")
    for result in asyncio.run(check_domains(domains)):
        table.add_row(result.domain, _STATUS_MARKUP[result.status], _via(result))
    console.print(table)


@app.command(help="Open the web page in your browser (needs the ui extra).")
def ui() -> None:
    if importlib.util.find_spec("streamlit") is None:
        console.print('[red]Streamlit is not installed.[/] Run: pip install "nametrawl\\[ui]"')
        raise typer.Exit(1)
    page = Path(__file__).with_name("app.py")
    raise typer.Exit(subprocess.call([sys.executable, "-m", "streamlit", "run", str(page)]))


def _settings(
    provider: str | None, model: str | None, base_url: str | None, tlds: str | None
) -> Settings:
    settings = Settings()
    settings.provider = provider or settings.provider
    settings.model = model or settings.model
    settings.base_url = base_url or settings.base_url
    settings.tlds = parse_tlds(tlds or "") or settings.tlds
    return settings


def _as_json(result: SearchResult, count: int) -> str:
    rows = [
        {"domain": s.domain, "status": s.status.value, "score": s.score}
        for s in result.available[:count]
    ]
    return json.dumps(rows, indent=2)


def _print_suggestions(result: SearchResult, count: int, tld_count: int) -> None:
    for warning in result.warnings:
        console.print(f"[yellow]Warning: {warning}[/]")
    shown = result.available[:count]
    table = Table(title=f"Available domains ({len(shown)} of {len(result.available)} found)")
    table.add_column("#", justify="right", style="dim")
    table.add_column("Domain", style="bold")
    table.add_column("Status")
    table.add_column("Score", justify="right")
    for rank, suggestion in enumerate(shown, 1):
        table.add_row(
            str(rank),
            suggestion.domain,
            _STATUS_MARKUP[suggestion.status],
            f"{suggestion.score:.0f}",
        )
    console.print(table)
    console.print(
        f"[dim]{result.labels_tried} names x {tld_count} TLDs over {result.rounds} round(s); "
        f"{len(result.taken)} taken, {len(result.unknown)} unknown. "
        "Confirm with a registrar before buying (premium names may cost more).[/]"
    )


def _via(result: CheckResult) -> str:
    return f"{result.source} ({result.detail})" if result.detail else result.source


if __name__ == "__main__":
    app()
