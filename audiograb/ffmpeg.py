"""FFmpeg availability detection for AudioGrab."""

from __future__ import annotations

import shutil
import sys

from rich.console import Console


def check_ffmpeg() -> bool:
    """Check whether FFmpeg is available on the system PATH."""
    return shutil.which("ffmpeg") is not None


def require_ffmpeg() -> None:
    """Ensure FFmpeg is installed, or exit with a helpful error message."""
    if check_ffmpeg():
        return

    console = Console(stderr=True)
    console.print(
        "[bold red]FFmpeg is not installed.[/bold red]\n"
        "AudioGrab requires FFmpeg for audio conversion.\n\n"
        "[bold]Install it:[/bold]\n"
        "  macOS:   [cyan]brew install ffmpeg[/cyan]\n"
        "  Ubuntu:  [cyan]sudo apt install ffmpeg[/cyan]\n"
        "  Windows: [link=https://ffmpeg.org/download.html]https://ffmpeg.org/download.html[/link]"
    )
    sys.exit(1)
