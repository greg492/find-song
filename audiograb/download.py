"""Download orchestrator — routes URLs to providers."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from audiograb.providers import Provider, registry

# Import provider modules to trigger registration side-effects
import audiograb.providers.youtube  # noqa: F401
import audiograb.providers.soundcloud  # noqa: F401
import audiograb.providers.spotify  # noqa: F401


def validate_url(url: str) -> Provider:
    """Resolve a URL to its provider.

    Raises ValueError if no provider supports the URL.
    """
    provider = registry.get_provider(url)
    if provider is None:
        raise ValueError(
            f"Unsupported URL: {url}\n"
            "AudioGrab supports: YouTube, SoundCloud, Spotify (track URLs)"
        )
    return provider


def extract_info(url: str) -> dict[str, Any]:
    """Extract metadata from a URL without downloading."""
    provider = validate_url(url)
    return provider.extract_info(url)


def download_audio(
    url: str,
    output_dir: Path,
    progress_callback: Callable[[float], None] | None = None,
) -> dict[str, Any]:
    """Download audio from a URL as MP3.

    Creates output_dir if it doesn't exist. Returns a dict with
    filepath, title, uploader, duration, and id.
    """
    provider = validate_url(url)
    output_dir.mkdir(parents=True, exist_ok=True)
    return provider.download(url, output_dir, progress_callback)
