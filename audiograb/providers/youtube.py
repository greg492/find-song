"""YouTube audio provider using yt-dlp Python API."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import yt_dlp


class YouTubeProvider:
    """Provider for YouTube audio downloads."""

    @property
    def name(self) -> str:
        """Provider name."""
        return "youtube"

    def can_handle(self, url: str) -> bool:
        """Return True if the URL is a YouTube URL."""
        lower = url.lower()
        return any(
            pattern in lower
            for pattern in (
                "youtube.com/watch",
                "youtu.be/",
                "youtube.com/shorts/",
                "music.youtube.com/watch",
            )
        )

    def extract_info(self, url: str) -> dict[str, Any]:
        """Extract metadata from a YouTube URL without downloading."""
        opts = {
            "quiet": True,
            "no_warnings": True,
        }
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
        except yt_dlp.utils.DownloadError as exc:
            raise ValueError(f"Could not extract info from URL: {url}") from exc

        return {
            "title": info.get("title"),
            "uploader": info.get("uploader"),
            "duration": info.get("duration"),
            "id": info.get("id"),
            "url": url,
        }

    def download(
        self,
        url: str,
        output_dir: Path,
        progress_callback: Callable[[float], None] | None = None,
    ) -> dict[str, Any]:
        """Download audio from YouTube as 320kbps MP3."""
        opts: dict[str, Any] = {
            "format": "bestaudio/best",
            "outtmpl": str(output_dir / "%(id)s.%(ext)s"),
            "postprocessors": [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "320",
                }
            ],
            "quiet": True,
            "noprogress": True,
            "no_warnings": True,
            "retries": 3,
        }
        if progress_callback is not None:
            opts["progress_hooks"] = [progress_callback]

        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)

        filepath = output_dir / f"{info['id']}.mp3"
        if not filepath.exists():
            raise FileNotFoundError(
                f"Expected MP3 file not found: {filepath}"
            )

        return {
            "filepath": filepath,
            "title": info.get("title"),
            "uploader": info.get("uploader"),
            "duration": info.get("duration"),
            "id": info.get("id"),
        }


# Register the provider when this module is imported
from audiograb.providers import registry  # noqa: E402

registry.register(YouTubeProvider())
