"""Batch download orchestrator with Rich Progress, retry, and error resilience."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TextColumn,
    TimeElapsedColumn,
)

from audiograb.config import load_config
from audiograb.metadata import process_metadata
from audiograb.providers.spotify import SpotifyProvider
from audiograb.utils import build_filename


@dataclass
class TrackResult:
    """Outcome of a single track download attempt."""

    track_name: str
    artist: str
    status: str  # "success" | "failed" | "skipped"
    filepath: Path | None = None
    error: str | None = None
    elapsed: float = 0.0


@dataclass
class BatchResult:
    """Aggregate result of a batch download operation."""

    playlist_name: str
    total: int
    succeeded: int = 0
    failed: int = 0
    skipped: int = 0
    results: list[TrackResult] = field(default_factory=list)
    elapsed: float = 0.0


def create_batch_progress(console: Console) -> Progress:
    """Create a Rich Progress instance configured for batch downloads."""
    return Progress(
        SpinnerColumn(),
        TextColumn("[bold blue]{task.description}"),
        BarColumn(bar_width=30),
        MofNCompleteColumn(),
        TimeElapsedColumn(),
        console=console,
    )


def _download_single_track(
    track_info: dict[str, Any],
    output_dir: Path,
    provider: SpotifyProvider,
    config: dict,
) -> dict[str, Any]:
    """Download a single track through the full pipeline (non-interactive).

    Replicates the _run_grab pipeline from cli.py but without prompts:
    search YouTube -> find best match -> fallback SoundCloud -> download -> tag -> rename.
    """
    artist = track_info["uploader"]
    title = track_info["title"]
    duration = track_info["duration"]

    # 1. Search YouTube for matching audio
    yt_entries = provider.search_youtube(artist, title, duration)
    matches = provider.find_best_match(yt_entries, duration)

    # 2. SoundCloud fallback if no YouTube matches
    if not matches:
        sc_entries = provider._search_soundcloud(artist, title)
        matches = provider.find_best_match(sc_entries, duration)

    # 3. No matches at all
    if not matches:
        raise ValueError(f"No matching audio found for '{artist} - {title}'")

    # 4. Auto-accept best match (batch mode — no confirmation prompt)
    best_entry, _ = matches[0]
    yt_url = best_entry["webpage_url"]

    # 5. Download audio
    result = provider.confirm_and_download(yt_url, track_info, output_dir)

    filepath: Path = result["filepath"]

    # 6. Process metadata (same as cli.py _run_grab steps 5-6)
    spotify_meta = result if result.get("spotify_metadata") else None
    metadata = process_metadata(
        filepath,
        result.get("title", ""),
        result.get("uploader"),
        config,
        spotify_metadata=spotify_meta,
    )

    # 7. Rename file to Title - Artist.mp3
    final_name = build_filename(metadata["title"], metadata["artist"])
    final_path = filepath.parent / f"{final_name}.mp3"

    if final_path.exists() and final_path != filepath:
        counter = 1
        while final_path.exists():
            final_path = filepath.parent / f"{final_name} ({counter}).mp3"
            counter += 1

    if final_path != filepath:
        filepath.rename(final_path)

    return {
        "filepath": final_path,
        "metadata": metadata,
    }


def run_batch(
    tracks: list[dict[str, Any]],
    playlist_name: str,
    output_dir: Path,
    console: Console,
    skipped_local: int = 0,
    max_retries: int = 3,
) -> BatchResult:
    """Orchestrate batch download of multiple tracks with progress and retry.

    Args:
        tracks: List of track info dicts from extract_playlist_tracks.
        playlist_name: Name of the playlist for display.
        output_dir: Directory to save downloaded files.
        console: Rich Console for output.
        skipped_local: Count of local files filtered during extraction.
        max_retries: Maximum retry attempts per track.

    Returns:
        BatchResult with per-track outcomes.
    """
    output_dir.mkdir(parents=True, exist_ok=True)

    config = load_config()
    provider = SpotifyProvider()
    batch_result = BatchResult(
        playlist_name=playlist_name,
        total=len(tracks) + skipped_local,
        skipped=skipped_local,
    )

    batch_start = time.monotonic()

    progress = create_batch_progress(console)
    try:
        with progress:
            task_id = progress.add_task(
                f"Downloading {playlist_name}", total=len(tracks)
            )

            for i, track_info in enumerate(tracks):
                track_name = track_info.get("title", "Unknown")
                artist = track_info.get("uploader", "Unknown")
                progress.update(
                    task_id,
                    description=f"[{i + 1}/{len(tracks)}] {track_name}",
                )

                track_start = time.monotonic()
                last_error: str | None = None

                for attempt in range(max_retries):
                    try:
                        dl_result = _download_single_track(
                            track_info, output_dir, provider, config
                        )
                        batch_result.succeeded += 1
                        batch_result.results.append(
                            TrackResult(
                                track_name=track_name,
                                artist=artist,
                                status="success",
                                filepath=dl_result["filepath"],
                                elapsed=time.monotonic() - track_start,
                            )
                        )
                        last_error = None
                        break
                    except KeyboardInterrupt:
                        raise
                    except Exception as exc:
                        last_error = str(exc)
                        if attempt < max_retries - 1:
                            time.sleep(1)

                if last_error is not None:
                    batch_result.failed += 1
                    batch_result.results.append(
                        TrackResult(
                            track_name=track_name,
                            artist=artist,
                            status="failed",
                            error=last_error,
                            elapsed=time.monotonic() - track_start,
                        )
                    )

                progress.update(task_id, advance=1)

    except KeyboardInterrupt:
        console.print("[yellow]Interrupted -- showing partial results[/yellow]")

    batch_result.elapsed = time.monotonic() - batch_start
    return batch_result


def show_batch_summary(result: BatchResult, console: Console) -> None:
    """Display a summary of the batch download results."""
    console.print()
    console.print(f"[bold]Batch complete:[/bold] {result.playlist_name}")
    console.print(f"  Succeeded: [green]{result.succeeded}[/green]")

    if result.failed > 0:
        console.print(f"  Failed:    [red]{result.failed}[/red]")
        for tr in result.results:
            if tr.status == "failed":
                console.print(f"    - {tr.track_name}: {tr.error}")

    if result.skipped > 0:
        console.print(f"  Skipped:   [yellow]{result.skipped}[/yellow]")

    console.print(f"  Time:      {result.elapsed:.1f}s")
