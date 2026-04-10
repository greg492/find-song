"""AudioGrab CLI — download audio as high-quality MP3."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import click
import questionary
from questionary import Choice, Style
import typer
from rich.console import Console
from rich.prompt import Confirm, Prompt
from rich.table import Table

from audiograb import __version__
from audiograb.batch import run_batch, show_batch_summary
from audiograb.config import load_config
from audiograb.download import download_audio, extract_info
from audiograb.ffmpeg import require_ffmpeg
from audiograb.metadata import process_metadata
from audiograb.providers.spotify import SpotifyProvider
from audiograb.search import SearchResult, search_all
from audiograb.utils import build_filename, format_duration, format_file_size

# Trigger provider registration
import audiograb.providers.youtube  # noqa: F401
import audiograb.providers.soundcloud  # noqa: F401
import audiograb.providers.spotify  # noqa: F401

console = Console(stderr=True)

_json_mode: bool = False


def _run_batch_grab(url: str, json_mode: bool = False) -> dict | None:
    """Batch grab pipeline for playlist URLs."""
    try:
        require_ffmpeg()

        # 1. Extract playlist tracks
        provider = SpotifyProvider()
        with console.status("[bold cyan]Loading playlist..."):
            playlist_name, tracks = provider.extract_playlist_tracks(url)

        if not tracks:
            console.print("[yellow]No downloadable tracks found in playlist.[/yellow]")
            raise typer.Exit(0)

        console.print(f"[bold green]Playlist:[/bold green] {playlist_name}")
        console.print(f"[dim]{len(tracks)} tracks found[/dim]")

        # 2. Prompt for download location (once for entire batch)
        config = load_config()
        default_dir = config.get(
            "output_dir", str(Path.home() / "Downloads" / "AudioGrab")
        )
        if json_mode:
            output_dir = Path(default_dir).expanduser()
        else:
            output_dir_str = Prompt.ask(
                "Download location",
                default=default_dir,
                console=console,
            )
            output_dir = Path(output_dir_str).expanduser()

        # 3. Run batch download
        start_time = time.time()
        batch_result = run_batch(
            tracks=tracks,
            playlist_name=playlist_name,
            output_dir=output_dir,
            console=console,
        )
        batch_result.elapsed = time.time() - start_time

        # 4. Show summary
        show_batch_summary(batch_result, console)

        # 5. Return data for JSON mode
        if json_mode:
            return {
                "playlist": batch_result.playlist_name,
                "total": batch_result.total,
                "succeeded": batch_result.succeeded,
                "failed": batch_result.failed,
                "skipped": batch_result.skipped,
                "timing": {"elapsed": round(batch_result.elapsed, 1)},
                "tracks": [
                    {
                        "title": r.track_name,
                        "artist": r.artist,
                        "status": r.status,
                        "file": str(r.filepath) if r.filepath else None,
                        "error": r.error,
                        "elapsed": round(r.elapsed, 1),
                    }
                    for r in batch_result.results
                ],
            }
        return None

    except KeyboardInterrupt:
        console.print("\n[yellow]Cancelled.[/yellow]")
        raise typer.Exit(130)
    except typer.Exit:
        raise
    except Exception as exc:
        console.print(f"[bold red]An unexpected error occurred:[/bold red] {exc}")
        raise typer.Exit(1)


def _run_grab(url: str) -> dict | None:
    """Core grab pipeline — shared by callback shortcut and grab command."""
    try:
        start_time = time.time()

        # 1. FFmpeg check
        require_ffmpeg()

        # 2. Validate URL and extract info
        with console.status("[bold cyan]Detecting source..."):
            try:
                info = extract_info(url)
            except ValueError as exc:
                console.print(f"[bold red]Error:[/bold red] {exc}")
                raise typer.Exit(1)

        video_title = info.get("title", "Unknown")
        console.print(f"[bold green]Found:[/bold green] {video_title}")

        # 3. Prompt for download location
        config = load_config()
        default_dir = config.get(
            "output_dir", str(Path.home() / "Downloads" / "AudioGrab")
        )
        if _json_mode:
            output_dir = Path(default_dir).expanduser()
        else:
            output_dir_str = Prompt.ask(
                "Download location",
                default=default_dir,
                console=console,
            )
            output_dir = Path(output_dir_str).expanduser()

        # 4. Download
        with console.status("[bold cyan]Downloading audio..."):
            try:
                result = download_audio(url, output_dir)
            except Exception as exc:
                console.print(f"[bold red]Download failed:[/bold red] {exc}")
                raise typer.Exit(1)

        # 4a. Handle Spotify confirmation flow
        if result.get("needs_confirmation"):
            spotify_info = result["spotify_info"]
            yt_match = result["youtube_match"]
            alternatives = result.get("alternatives", [])

            # Show the best match
            console.print(
                f"[bold green]Found:[/bold green] {yt_match['title']}"
            )
            console.print(
                f"  [dim]Channel:[/dim]  {yt_match.get('uploader', 'Unknown')}"
            )
            console.print(
                f"  [dim]Duration:[/dim] {format_duration(int(yt_match.get('duration', 0)))} "
                f"(Spotify: {format_duration(int(spotify_info.get('duration', 0)))})"
            )

            # In JSON mode, auto-accept best match (no interactive prompt)
            confirmed = _json_mode or Confirm.ask("Download?", default=True, console=console)
            if not confirmed:
                # Show alternatives if available
                if alternatives:
                    console.print("\n[bold]Alternatives:[/bold]")
                    for i, alt in enumerate(alternatives, 1):
                        console.print(
                            f"  {i}. {alt['title']} "
                            f"({format_duration(int(alt.get('duration', 0)))}) "
                            f"— {alt.get('uploader', 'Unknown')}"
                        )
                    choice = Prompt.ask(
                        "Pick a number or 'q' to cancel",
                        default="q",
                        console=console,
                    )
                    if choice == "q" or not choice.isdigit():
                        console.print("[yellow]Cancelled.[/yellow]")
                        raise typer.Exit(0)
                    idx = int(choice) - 1
                    if 0 <= idx < len(alternatives):
                        yt_match = alternatives[idx]
                    else:
                        console.print("[yellow]Cancelled.[/yellow]")
                        raise typer.Exit(0)
                else:
                    console.print("[yellow]Cancelled.[/yellow]")
                    raise typer.Exit(0)

            # Perform the actual download via SpotifyProvider
            from audiograb.providers import registry

            provider = registry.get_provider(url)
            if not isinstance(provider, SpotifyProvider):
                console.print("[bold red]Error:[/bold red] Provider mismatch")
                raise typer.Exit(1)

            with console.status("[bold cyan]Downloading audio..."):
                try:
                    result = provider.confirm_and_download(
                        yt_match["webpage_url"],
                        spotify_info,
                        output_dir,
                    )
                except Exception as exc:
                    console.print(
                        f"[bold red]Download failed:[/bold red] {exc}"
                    )
                    raise typer.Exit(1)

        filepath: Path = result["filepath"]

        # 5. Process metadata
        spotify_meta = None
        if result.get("spotify_metadata"):
            spotify_meta = result

        with console.status("[bold cyan]Tagging metadata..."):
            metadata = process_metadata(
                filepath,
                result.get("title", ""),
                result.get("uploader"),
                config,
                spotify_metadata=spotify_meta,
            )

        # 6. Rename file to Title - Artist.mp3
        final_name = build_filename(metadata["title"], metadata["artist"])
        final_path = filepath.parent / f"{final_name}.mp3"

        if final_path.exists() and final_path != filepath:
            # Handle conflict — append numeric suffix
            counter = 1
            while final_path.exists():
                final_path = filepath.parent / f"{final_name} ({counter}).mp3"
                counter += 1

        if final_path != filepath:
            filepath.rename(final_path)

        # 7. Print summary
        duration = result.get("duration") or 0
        file_size = final_path.stat().st_size

        console.print()
        console.print("[bold green]Done![/bold green]")
        console.print(
            f"  [dim]Title:[/dim]    [bold]{metadata['title']}[/bold]"
        )
        console.print(f"  [dim]Artist:[/dim]   {metadata['artist']}")
        if metadata.get("album"):
            console.print(f"  [dim]Album:[/dim]    {metadata['album']}")
        console.print(
            f"  [dim]Duration:[/dim] {format_duration(int(duration))}"
        )
        console.print("  [dim]Quality:[/dim]  320kbps MP3")
        console.print(f"  [dim]Size:[/dim]     {format_file_size(file_size)}")
        console.print(f"  [dim]File:[/dim]     {final_path}")

        # 8. Return data for JSON consumers
        return {
            "status": "success",
            "track": {
                "title": metadata["title"],
                "artist": metadata["artist"],
                "album": metadata.get("album"),
                "duration": int(duration),
            },
            "file": {
                "path": str(final_path),
                "size": file_size,
            },
            "timing": {"elapsed": round(time.time() - start_time, 1)},
            "errors": [],
        }

    except KeyboardInterrupt:
        console.print("\n[yellow]Cancelled.[/yellow]")
        raise typer.Exit(130)
    except typer.Exit:
        raise
    except Exception as exc:
        console.print(
            f"[bold red]An unexpected error occurred:[/bold red] {exc}"
        )
        raise typer.Exit(1)


class _BareURLGroup(typer.core.TyperGroup):
    """Custom Click group that treats unknown 'subcommands' as bare URLs.

    When the user runs ``audiograb https://...``, Click sees the URL as
    an unknown command name.  Instead of erroring, we redirect to grab.
    """

    def resolve_command(self, ctx: click.Context, args: list[str]):  # type: ignore[override]
        try:
            return super().resolve_command(ctx, args)
        except click.UsageError:
            # If the first arg looks like a URL, treat it as `grab <url>`
            if args and (
                args[0].startswith("http://")
                or args[0].startswith("https://")
            ):
                return super().resolve_command(ctx, ["grab"] + args)
            raise


app = typer.Typer(
    name="audiograb",
    help="Download audio as high-quality MP3",
    add_completion=False,
    invoke_without_command=True,
    cls=_BareURLGroup,
)


def _version_callback(value: bool) -> None:
    if value:
        print(f"audiograb {__version__}")
        raise typer.Exit()


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    json_output: bool = typer.Option(
        False, "--json", help="Output JSON to stdout (suppresses Rich formatting)."
    ),
    version: bool = typer.Option(
        None,
        "--version",
        "-V",
        help="Show version and exit.",
        callback=_version_callback,
        is_eager=True,
    ),
) -> None:
    """Download audio as high-quality MP3."""
    global _json_mode
    _json_mode = json_output
    if json_output:
        console.quiet = True
    if ctx.invoked_subcommand is None:
        print(ctx.get_help())


@app.command()
def grab(
    url: str = typer.Argument(..., help="URL to download"),
) -> None:
    """Download audio from a URL as high-quality MP3."""
    # Detect Spotify playlists and route to batch pipeline
    provider = SpotifyProvider()
    if provider.can_handle(url) and provider.is_playlist(url):
        result = _run_batch_grab(url, json_mode=_json_mode)
        if result and _json_mode:
            print(json.dumps(result, indent=2, default=str))
        return

    result = _run_grab(url)
    if _json_mode and result:
        print(json.dumps(result, indent=2, default=str))


_PLATFORM_COLORS = {
    "youtube": "red",
    "spotify": "green",
    "soundcloud": "yellow",
}

_PLATFORM_LABELS = {
    "youtube": "YouTube",
    "spotify": "Spotify",
    "soundcloud": "SoundCloud",
}


def _display_results(results: list[SearchResult]) -> None:
    """Render search results as a Rich table on stderr."""
    table = Table(title="Search Results")
    table.add_column("#", style="dim", width=3)
    table.add_column("Platform", width=12)
    table.add_column("Title", min_width=20)
    table.add_column("Artist", min_width=15)
    table.add_column("Duration", width=8, justify="right")
    table.add_column("Quality", width=12)

    for i, r in enumerate(results, 1):
        color = _PLATFORM_COLORS.get(r.platform, "white")
        label = _PLATFORM_LABELS.get(r.platform, r.platform)
        table.add_row(
            str(i),
            f"[{color}]{label}[/{color}]",
            r.title,
            r.artist,
            format_duration(int(r.duration)),
            r.source_quality,
        )

    console.print(table)


@app.command()
def search(
    query: str = typer.Argument(..., help="Track name to search for"),
) -> None:
    """Search for tracks across YouTube, Spotify, and SoundCloud."""
    try:
        with console.status("[bold cyan]Searching..."):
            results = search_all(query)

        if not results:
            if _json_mode:
                print(json.dumps({"query": query, "results": []}, indent=2))
                return
            console.print(
                f"[yellow]No results found for '{query}'. "
                "Try broader search terms or check spelling.[/yellow]"
            )
            raise typer.Exit(0)

        # JSON mode: output results and return (skip table and interactive selection)
        if _json_mode:
            json_results = {
                "query": query,
                "results": [
                    {
                        "title": r.title,
                        "artist": r.artist,
                        "duration": int(r.duration),
                        "platform": r.platform,
                        "url": r.url,
                        "quality": r.source_quality,
                    }
                    for r in results
                ],
            }
            print(json.dumps(json_results, indent=2, default=str))
            return

        _display_results(results)

        # Non-interactive terminal — show table only
        if not sys.stdin.isatty():
            console.print(
                "[dim]Non-interactive terminal — run in a terminal "
                "for selection.[/dim]"
            )
            raise typer.Exit(0)

        # Interactive selection with questionary
        custom_style = Style(
            [
                ("youtube", "fg:#ff0000"),
                ("spotify", "fg:#1db954"),
                ("soundcloud", "fg:#ff5500"),
                ("text", ""),
                ("highlighted", "bold"),
            ]
        )

        choices = [
            Choice(
                title=[
                    (
                        f"class:{r.platform}",
                        f"[{r.platform[:2].upper()}]",
                    ),
                    (
                        "class:text",
                        f" {r.title} - {r.artist} "
                        f"({format_duration(int(r.duration))})",
                    ),
                ],
                value=r,
            )
            for r in results
        ]

        selected = questionary.select(
            "Select a track to download:",
            choices=choices,
            style=custom_style,
            use_arrow_keys=True,
        ).ask()

        if selected is None:
            console.print("[yellow]Cancelled.[/yellow]")
            return

        console.print(
            f"[bold green]Selected:[/bold green] {selected.title} "
            f"- {selected.artist} ({_PLATFORM_LABELS.get(selected.platform, selected.platform)})"
        )

        _run_grab(selected.url)

    except KeyboardInterrupt:
        console.print("\n[yellow]Cancelled.[/yellow]")
        raise typer.Exit(130)
    except typer.Exit:
        raise
    except Exception as exc:
        console.print(
            f"[bold red]An unexpected error occurred:[/bold red] {exc}"
        )
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
