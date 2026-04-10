"""Search backend — unified search across YouTube, SoundCloud, and Spotify."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass

import yt_dlp

from audiograb.config import load_config
from audiograb.metadata import get_spotify_client


@dataclass
class SearchResult:
    """A single search result from any platform."""

    title: str
    artist: str
    duration: int  # seconds
    platform: str  # "youtube" | "spotify" | "soundcloud"
    url: str  # direct URL for download
    source_quality: str  # "official" | "lyric video" | "live" | "remix" | "cover" | "acoustic" | "unknown"


def classify_source_quality(title: str) -> str:
    """Classify a video/track title into a source quality category.

    Uses simple keyword matching (case-insensitive).
    """
    lower = title.lower()

    if "official" in lower and any(
        word in lower for word in ("audio", "video", "music")
    ):
        return "official"
    if "lyric" in lower:
        return "lyric video"
    if "live" in lower:
        return "live"
    if "remix" in lower:
        return "remix"
    if "cover" in lower:
        return "cover"
    if "acoustic" in lower:
        return "acoustic"
    return "unknown"


def score_relevance(result: SearchResult, query: str) -> float:
    """Score how relevant a search result is to the query.

    Higher scores = more relevant. Factors in term overlap and source quality.
    """
    query_terms = query.lower().split()
    haystack = f"{result.title} {result.artist}".lower()
    matches = sum(1 for term in query_terms if term in haystack)
    score = matches / max(len(query_terms), 1)

    # Bonus for official sources
    if result.source_quality == "official":
        score += 0.1

    # Penalty for live/cover/remix
    if result.source_quality in ("live", "cover", "remix"):
        score -= 0.05

    return score


def search_youtube(query: str, limit: int = 3) -> list[SearchResult]:
    """Search YouTube using yt-dlp ytsearch extractor."""
    try:
        opts = {"quiet": True, "no_warnings": True}
        with yt_dlp.YoutubeDL(opts) as ydl:
            result = ydl.extract_info(f"ytsearch{limit}:{query}", download=False)

        entries = result.get("entries", []) if result else []
        results = []
        for entry in entries:
            if entry is None:
                continue
            results.append(
                SearchResult(
                    title=entry.get("title", "Unknown"),
                    artist=entry.get("uploader") or entry.get("channel", "Unknown"),
                    duration=entry.get("duration", 0) or 0,
                    platform="youtube",
                    url=entry.get("webpage_url", ""),
                    source_quality=classify_source_quality(
                        entry.get("title", "")
                    ),
                )
            )
        return results
    except Exception:
        return []


def search_soundcloud(query: str, limit: int = 3) -> list[SearchResult]:
    """Search SoundCloud using yt-dlp scsearch extractor."""
    try:
        opts = {"quiet": True, "no_warnings": True}
        with yt_dlp.YoutubeDL(opts) as ydl:
            result = ydl.extract_info(f"scsearch{limit}:{query}", download=False)

        entries = result.get("entries", []) if result else []
        results = []
        for entry in entries:
            if entry is None:
                continue
            results.append(
                SearchResult(
                    title=entry.get("title", "Unknown"),
                    artist=entry.get("uploader") or entry.get("channel", "Unknown"),
                    duration=entry.get("duration", 0) or 0,
                    platform="soundcloud",
                    url=entry.get("webpage_url", ""),
                    source_quality=classify_source_quality(
                        entry.get("title", "")
                    ),
                )
            )
        return results
    except Exception:
        return []


def search_spotify(query: str, limit: int = 3) -> list[SearchResult]:
    """Search Spotify using spotipy. Returns empty list without credentials."""
    try:
        config = load_config()
        sp = get_spotify_client(
            config.get("spotify_client_id", ""),
            config.get("spotify_client_secret", ""),
        )
        if sp is None:
            return []

        raw = sp.search(q=query, type="track", limit=limit)
        tracks = raw.get("tracks", {}).get("items", [])
        results = []
        for track in tracks:
            results.append(
                SearchResult(
                    title=track["name"],
                    artist=track["artists"][0]["name"],
                    duration=track["duration_ms"] // 1000,
                    platform="spotify",
                    url=track["external_urls"]["spotify"],
                    source_quality="official",
                )
            )
        return results
    except Exception:
        return []


def search_all(query: str) -> list[SearchResult]:
    """Search all platforms in parallel and return relevance-ranked results."""
    all_results: list[SearchResult] = []

    with ThreadPoolExecutor(max_workers=3) as executor:
        futures = {
            executor.submit(search_youtube, query): "youtube",
            executor.submit(search_soundcloud, query): "soundcloud",
            executor.submit(search_spotify, query): "spotify",
        }
        for future in as_completed(futures):
            try:
                all_results.extend(future.result())
            except Exception:
                pass  # Platform failure is non-fatal

    all_results.sort(key=lambda r: score_relevance(r, query), reverse=True)
    return all_results
