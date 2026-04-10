# find-song

Search and download audio from YouTube, Spotify, and SoundCloud as high-quality 320kbps MP3s. Works as a CLI tool and a Claude Code skill.

## Quick Start

### Prerequisites

- Python 3.10+
- [uv](https://docs.astral.sh/uv/) (Python package manager)
- [FFmpeg](https://ffmpeg.org/) (`brew install ffmpeg` on macOS)

### Install

```bash
git clone https://github.com/greg492/find-song.git ~/find-song
cd ~/find-song
uv sync
```

### Use

```bash
# Download from YouTube
uv run audiograb grab "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

# Download from SoundCloud
uv run audiograb grab "https://soundcloud.com/artist/track"

# Download from Spotify (matches on YouTube)
uv run audiograb grab "https://open.spotify.com/track/..."

# Search across all platforms
uv run audiograb search "never gonna give you up"

# Download a Spotify playlist
uv run audiograb grab "https://open.spotify.com/playlist/..."

# JSON output (for scripting/agents)
uv run audiograb --json search "bohemian rhapsody"
```

## Claude Code Skill

find-song includes a Claude Code skill so any agent can search and download audio through natural language.

### Install the skill

```bash
mkdir -p ~/.claude/skills/find-song
cp ~/find-song/.claude/skills/find-song/SKILL.md ~/.claude/skills/find-song/SKILL.md
```

### Use with Claude

- `/find-song never gonna give you up` - search and download
- `"Can you find me Bohemian Rhapsody?"` - natural language works too
- `"Download this: https://www.youtube.com/watch?v=..."` - direct URL

## Spotify Setup (Optional)

Spotify search and playlist downloads require API credentials. Without them, YouTube and SoundCloud still work.

1. Go to [Spotify Developer Dashboard](https://developer.spotify.com/dashboard)
2. Create an app (redirect URI can be `http://localhost`)
3. Set environment variables:

```bash
export SPOTIFY_CLIENT_ID="your_client_id"
export SPOTIFY_CLIENT_SECRET="your_client_secret"
```

## Features

- Download from YouTube, SoundCloud, and Spotify
- Search across all three platforms simultaneously
- Interactive arrow-key result selection
- Spotify playlist batch downloads with progress bars
- ID3 metadata tagging (artist, title, album art)
- 320kbps MP3 output
- `--json` flag for machine-readable output
- Claude Code skill for agent-driven downloads
- Retry on failure, skip-on-error for playlists

## Commands

| Command | Description |
|---------|-------------|
| `audiograb grab <url>` | Download audio from URL |
| `audiograb search <query>` | Search all platforms |
| `audiograb <url>` | Shortcut for grab |
| `ag <url>` | Short alias |
| `--json` | JSON output on any command |

## License

MIT
