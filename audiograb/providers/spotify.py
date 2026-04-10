"""Spotify bridge provider — reads metadata from Spotify, downloads audio from YouTube."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import spotipy
import yt_dlp
from spotipy.oauth2 import SpotifyClientCredentials

from audiograb.config import load_config


class SpotifyProvider:
    """Provider that bridges Spotify metadata to YouTube/SoundCloud audio.

    Spotify URLs don't have downloadable audio. This provider fetches
    authoritative metadata from the Spotify API, searches YouTube for
    a matching track (with duration filtering), and downloads the audio.
    """

    @property
    def name(self) -> str:
        """Provider name."""
        return "spotify"

    def can_handle(self, url: str) -> bool:
        """Return True if the URL is a Spotify track or playlist URL."""
        lower = url.lower()
        return "open.spotify.com/" in lower and (
            "/track/" in lower or "/playlist/" in lower
        )

    def is_playlist(self, url: str) -> bool:
        """Return True if the URL is a Spotify playlist URL."""
        return "/playlist/" in url.lower()

    def _get_client(self) -> spotipy.Spotify:
        """Create a Spotify API client from config credentials."""
        config = load_config()
        return spotipy.Spotify(auth_manager=SpotifyClientCredentials(
            client_id=config.get("spotify_client_id", ""),
            client_secret=config.get("spotify_client_secret", ""),
        ))

    def _track_to_info(self, track: dict) -> dict[str, Any]:
        """Convert a Spotify API track object to the standard info dict format."""
        images = track.get("album", {}).get("images", [])
        return {
            "title": track["name"],
            "uploader": track["artists"][0]["name"],
            "duration": track["duration_ms"] // 1000,
            "id": track["id"],
            "url": track["external_urls"]["spotify"],
            "album": track.get("album", {}).get("name"),
            "album_art_url": images[0]["url"] if images else None,
            "all_artists": ", ".join(a["name"] for a in track["artists"]),
            "spotify_metadata": True,
        }

    def extract_info(self, url: str) -> dict[str, Any]:
        """Extract metadata from a Spotify track URL via the Spotify API."""
        try:
            sp = self._get_client()
            track = sp.track(url)
        except Exception as exc:
            raise ValueError(
                f"Could not fetch Spotify metadata: {url}. Check Spotify credentials."
            ) from exc

        return self._track_to_info(track)

    def extract_playlist_tracks(self, url: str) -> tuple[str, list[dict[str, Any]]]:
        """Return (playlist_name, list_of_track_info_dicts) with full pagination.

        Local files and None tracks in the playlist are filtered out.
        """
        sp = self._get_client()
        playlist_meta = sp.playlist(url, fields="name,tracks.total")
        name = playlist_meta["name"]

        tracks: list[dict[str, Any]] = []
        results = sp.playlist_items(
            url, limit=50, offset=0,
            fields="next,items(track(name,id,duration_ms,artists,album,external_urls,is_local))",
        )
        while results:
            for item in results.get("items", []):
                track = item.get("track")
                if not track or track.get("is_local"):
                    continue
                tracks.append(self._track_to_info(track))
            results = sp.next(results) if results.get("next") else None
        return name, tracks

    def search_youtube(
        self, artist: str, title: str, target_duration: int
    ) -> list[dict[str, Any]]:
        """Search YouTube for matching tracks using yt-dlp ytsearch."""
        query = f"ytsearch5:{artist} {title}"
        opts = {"quiet": True, "no_warnings": True}
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                result = ydl.extract_info(query, download=False)
        except Exception:
            return []

        entries = result.get("entries", []) if result else []
        return [
            {
                "title": entry.get("title", "Unknown"),
                "duration": entry.get("duration", 0) or 0,
                "webpage_url": entry.get("webpage_url", ""),
                "uploader": entry.get("uploader") or entry.get("channel", "Unknown"),
            }
            for entry in entries
            if entry is not None
        ]

    def _search_soundcloud(
        self, artist: str, title: str
    ) -> list[dict[str, Any]]:
        """Search SoundCloud as fallback using yt-dlp scsearch."""
        query = f"scsearch5:{artist} {title}"
        opts = {"quiet": True, "no_warnings": True}
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                result = ydl.extract_info(query, download=False)
        except Exception:
            return []

        entries = result.get("entries", []) if result else []
        return [
            {
                "title": entry.get("title", "Unknown"),
                "duration": entry.get("duration", 0) or 0,
                "webpage_url": entry.get("webpage_url", ""),
                "uploader": entry.get("uploader") or entry.get("channel", "Unknown"),
            }
            for entry in entries
            if entry is not None
        ]

    def find_best_match(
        self, entries: list[dict], target_duration: int, threshold: int = 10
    ) -> list[tuple[dict, int]]:
        """Filter entries by duration proximity and sort by closest match.

        Returns list of (entry, difference_seconds) tuples.
        """
        matches = []
        for entry in entries:
            diff = abs(entry.get("duration", 0) - target_duration)
            if diff <= threshold:
                matches.append((entry, diff))
        matches.sort(key=lambda x: x[1])
        return matches

    def download(
        self,
        url: str,
        output_dir: Path,
        progress_callback: Callable[[float], None] | None = None,
    ) -> dict[str, Any]:
        """Orchestrate the Spotify bridge flow.

        Returns a dict with needs_confirmation=True and match data.
        The actual download happens in confirm_and_download() after
        user approval.
        """
        if self.is_playlist(url):
            raise ValueError(
                "Playlist URLs are handled by the batch download flow. "
                "Use `audiograb grab <playlist-url>` which auto-detects playlists."
            )

        # 1. Fetch Spotify metadata
        spotify_info = self.extract_info(url)
        artist = spotify_info["uploader"]
        title = spotify_info["title"]
        duration = spotify_info["duration"]

        # 2. Search YouTube for matching audio
        yt_entries = self.search_youtube(artist, title, duration)
        matches = self.find_best_match(yt_entries, duration)

        # 3. SoundCloud fallback if no YouTube matches
        if not matches:
            sc_entries = self._search_soundcloud(artist, title)
            matches = self.find_best_match(sc_entries, duration)

        # 4. No matches at all
        if not matches:
            raise ValueError(
                f"No matching audio found for '{artist} - {title}'. "
                f"Try searching manually with: audiograb search \"{artist} {title}\""
            )

        # 5. Return confirmation data for CLI
        best_entry, _ = matches[0]
        alternatives = [entry for entry, _ in matches[1:]]

        return {
            "needs_confirmation": True,
            "spotify_info": spotify_info,
            "youtube_match": best_entry,
            "alternatives": alternatives,
        }

    def confirm_and_download(
        self,
        youtube_url: str,
        spotify_info: dict[str, Any],
        output_dir: Path,
        progress_callback: Callable[[float], None] | None = None,
    ) -> dict[str, Any]:
        """Download audio from YouTube after user confirms the match.

        Tags come from Spotify metadata, audio comes from YouTube.
        """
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
            info = ydl.extract_info(youtube_url, download=True)

        filepath = output_dir / f"{info['id']}.mp3"
        if not filepath.exists():
            raise FileNotFoundError(
                f"Expected MP3 file not found: {filepath}"
            )

        return {
            "filepath": filepath,
            "title": spotify_info["title"],
            "uploader": spotify_info["uploader"],
            "duration": spotify_info["duration"],
            "id": info["id"],
            "spotify_metadata": True,
            "album": spotify_info.get("album"),
            "album_art_url": spotify_info.get("album_art_url"),
            "all_artists": spotify_info.get("all_artists"),
        }


# Register the provider when this module is imported
from audiograb.providers import registry  # noqa: E402

registry.register(SpotifyProvider())
