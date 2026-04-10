"""Provider protocol and registry for audio sources."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Protocol, runtime_checkable


@runtime_checkable
class Provider(Protocol):
    """Protocol defining the interface for audio providers."""

    @property
    def name(self) -> str:
        """Provider name (e.g., 'youtube')."""
        ...

    def can_handle(self, url: str) -> bool:
        """Return True if this provider can handle the given URL."""
        ...

    def extract_info(self, url: str) -> dict[str, Any]:
        """Extract metadata from the URL without downloading."""
        ...

    def download(
        self,
        url: str,
        output_dir: Path,
        progress_callback: Callable[[float], None] | None = None,
    ) -> dict[str, Any]:
        """Download audio and return info dict.

        Returns a dict with keys: filepath, title, uploader, duration, id.
        """
        ...


class ProviderRegistry:
    """Registry that maps URLs to the appropriate provider."""

    def __init__(self) -> None:
        self._providers: list[Provider] = []

    def register(self, provider: Provider) -> None:
        """Register a provider instance."""
        self._providers.append(provider)

    def get_provider(self, url: str) -> Provider | None:
        """Return the first provider that can handle the URL, or None."""
        for provider in self._providers:
            if provider.can_handle(url):
                return provider
        return None


registry = ProviderRegistry()
