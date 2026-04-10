"""Utility functions for AudioGrab."""

from __future__ import annotations

import re

# Characters unsafe for most filesystems
_UNSAFE_CHARS = re.compile(r'[/\\:*?"<>|]')


def sanitize_filename(name: str) -> str:
    """Remove or replace characters that are unsafe for filesystems.

    Replaces / \\ : * ? \" < > | with underscores, strips leading/trailing
    whitespace and dots, and truncates to 200 characters.
    """
    name = _UNSAFE_CHARS.sub("_", name)
    name = name.strip().strip(".")
    return name[:200]


def format_duration(seconds: int) -> str:
    """Convert a duration in seconds to a human-readable string.

    Returns 'M:SS' for durations under an hour, 'H:MM:SS' otherwise.
    """
    if seconds < 0:
        seconds = 0
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def format_file_size(size_bytes: int) -> str:
    """Convert a size in bytes to a human-readable string (e.g., '3.2 MB')."""
    if size_bytes < 0:
        size_bytes = 0
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    if size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f} MB"
    return f"{size_bytes / (1024 * 1024 * 1024):.1f} GB"


def build_filename(title: str, artist: str) -> str:
    """Build a sanitized filename from title and artist.

    If artist is 'Unknown Artist' or empty, uses title only.
    """
    if artist and artist != "Unknown Artist":
        return sanitize_filename(f"{title} - {artist}")
    return sanitize_filename(title)
