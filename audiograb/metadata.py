"""Metadata processing — title parsing, Spotify enrichment, and ID3 tagging."""

from __future__ import annotations

import sys
from pathlib import Path

import requests
import youtube_title_parse
from mutagen.id3 import APIC, TALB, TIT2, TPE1
from mutagen.mp3 import MP3
from rich.console import Console

_stderr = Console(stderr=True)

# Track whether the Spotify hint has been shown this session
_spotify_hint_shown = False


def parse_title(title: str, uploader: str | None = None) -> tuple[str, str]:
    """Parse a video title into (artist, song_title).

    Fallback chain:
      1. youtube-title-parse library
      2. Manual split on ' - '
      3. (uploader or 'Unknown Artist', title)
    """
    # 1. Try youtube-title-parse
    try:
        result = youtube_title_parse.get_artist_title(title)
        if result is not None:
            artist, parsed = result
            if artist and parsed:
                return artist.strip(), parsed.strip()
    except Exception:
        pass

    # 2. Manual split on first ' - '
    if " - " in title:
        parts = title.split(" - ", 1)
        return parts[0].strip(), parts[1].strip()

    # 3. Fallback to uploader / Unknown Artist
    return (uploader or "Unknown Artist"), title.strip()


def get_spotify_client(
    client_id: str, client_secret: str
) -> "spotipy.Spotify | None":
    """Create a Spotify client, or return None if credentials are missing.

    Never raises — enrichment is best-effort.
    """
    if not client_id or not client_secret:
        return None
    try:
        import spotipy
        from spotipy.oauth2 import SpotifyClientCredentials

        auth_manager = SpotifyClientCredentials(
            client_id=client_id, client_secret=client_secret
        )
        return spotipy.Spotify(auth_manager=auth_manager)
    except Exception:
        return None


def enrich_from_spotify(
    sp: "spotipy.Spotify | None", artist: str, title: str
) -> dict | None:
    """Search Spotify for enriched metadata.

    Returns dict with artist, title, album, album_art_url or None.
    Never raises — enrichment is best-effort.
    """
    if sp is None:
        return None
    try:
        # Targeted search first
        results = sp.search(
            q=f"track:{title} artist:{artist}", type="track", limit=5
        )
        tracks = results.get("tracks", {}).get("items", [])

        # Broader search if no results
        if not tracks:
            results = sp.search(q=f"{artist} {title}", type="track", limit=5)
            tracks = results.get("tracks", {}).get("items", [])

        if not tracks:
            return None

        track = tracks[0]
        images = track.get("album", {}).get("images", [])
        return {
            "artist": track["artists"][0]["name"],
            "title": track["name"],
            "album": track.get("album", {}).get("name"),
            "album_art_url": images[0]["url"] if images else None,
        }
    except Exception:
        return None


def download_album_art(url: str | None) -> bytes | None:
    """Fetch album art from a URL.

    Never raises — album art is best-effort.
    """
    if url is None:
        return None
    try:
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        return resp.content
    except Exception:
        return None


def tag_mp3(
    filepath: Path,
    artist: str,
    title: str,
    album: str | None = None,
    album_art_data: bytes | None = None,
) -> None:
    """Write ID3 tags to an MP3 file."""
    audio = MP3(filepath)
    if audio.tags is None:
        audio.add_tags()

    audio.tags.add(TIT2(encoding=3, text=[title]))
    audio.tags.add(TPE1(encoding=3, text=[artist]))

    if album:
        audio.tags.add(TALB(encoding=3, text=[album]))

    if album_art_data:
        audio.tags.add(
            APIC(
                encoding=3,
                mime="image/jpeg",
                type=3,
                desc="Cover",
                data=album_art_data,
            )
        )

    audio.save()


def process_metadata(
    filepath: Path,
    title: str,
    uploader: str | None,
    config: dict,
    spotify_metadata: dict | None = None,
) -> dict:
    """Orchestrate the full metadata pipeline: parse, enrich, tag.

    When spotify_metadata is provided, skips the parse+enrich pipeline
    and uses authoritative Spotify data directly.

    Returns dict with artist, title, album (or None), has_art (bool).
    """
    global _spotify_hint_shown

    if spotify_metadata:
        # Spotify-sourced: use authoritative metadata directly
        final_artist = spotify_metadata.get("all_artists") or spotify_metadata["uploader"]
        final_title = spotify_metadata["title"]
        album = spotify_metadata.get("album")
        album_art_data = download_album_art(spotify_metadata.get("album_art_url"))
    else:
        # YouTube/SoundCloud: existing parse + enrich pipeline
        artist, parsed_title = parse_title(title, uploader)

        # Spotify enrichment (gracefully optional)
        sp = get_spotify_client(
            config.get("spotify_client_id", ""),
            config.get("spotify_client_secret", ""),
        )
        enriched = enrich_from_spotify(sp, artist, parsed_title)

        if enriched:
            final_artist = enriched["artist"]
            final_title = enriched["title"]
            album = enriched.get("album")
            album_art_data = download_album_art(enriched.get("album_art_url"))
        else:
            final_artist = artist
            final_title = parsed_title
            album = None
            album_art_data = None

            # Show hint if Spotify was not configured (not just no match)
            if sp is None and not _spotify_hint_shown:
                _stderr.print(
                    "[dim]Tip: Configure Spotify credentials for better metadata. "
                    "See: audiograb config --help[/dim]"
                )
                _spotify_hint_shown = True

    tag_mp3(filepath, final_artist, final_title, album, album_art_data)

    return {
        "artist": final_artist,
        "title": final_title,
        "album": album,
        "has_art": album_art_data is not None,
    }
