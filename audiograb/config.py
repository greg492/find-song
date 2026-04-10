"""Configuration management for AudioGrab."""

from __future__ import annotations

import json
import os
from pathlib import Path

CONFIG_DIR: Path = Path.home() / ".config" / "audiograb"
CONFIG_FILE: Path = CONFIG_DIR / "config.json"

DEFAULT_CONFIG: dict[str, str] = {
    "output_dir": str(Path.home() / "Downloads" / "AudioGrab"),
    "spotify_client_id": "",
    "spotify_client_secret": "",
}


def load_config() -> dict[str, str]:
    """Load configuration from disk, merging with defaults.

    Returns DEFAULT_CONFIG values if no config file exists.
    Any new keys added to DEFAULT_CONFIG will be included even
    if the saved config file predates them.
    """
    config = DEFAULT_CONFIG.copy()
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE) as f:
            saved = json.load(f)
        config.update(saved)

    # Fall back to environment variables for Spotify credentials when empty
    if not config.get("spotify_client_id"):
        config["spotify_client_id"] = os.environ.get("SPOTIFY_CLIENT_ID", "")
    if not config.get("spotify_client_secret"):
        config["spotify_client_secret"] = os.environ.get("SPOTIFY_CLIENT_SECRET", "")

    return config


def save_config(config: dict[str, str]) -> None:
    """Save configuration to disk.

    Creates the config directory if it does not exist.
    """
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_FILE, "w") as f:
        json.dump(config, f, indent=2)


def get_output_dir() -> Path:
    """Return the configured output directory, creating it if needed."""
    output_dir = Path(load_config()["output_dir"])
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir
