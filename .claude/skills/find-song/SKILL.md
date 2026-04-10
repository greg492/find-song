---
name: find-song
description: "Search for songs, download audio from YouTube/Spotify/SoundCloud URLs, grab tracks by name, or download playlists. Use when user says 'find me [song]', 'download [URL]', 'grab [track]', 'get me [music]'."
allowed-tools: Bash(audiograb *) Bash(ag *) Bash(uv run *)
---

# find-song

Search for and download audio tracks as high-quality MP3 files using the audiograb CLI. This skill wraps the `audiograb` command-line tool, which supports YouTube, Spotify, and SoundCloud. All CLI output is JSON when invoked with `--json`.

## CLI Availability

Try the direct command first:

```bash
audiograb --json search "test"
```

If you get "command not found", fall back to:

```bash
uv run --project ~/audiograb audiograb --json search "test"
```

Whichever works, use that form for all subsequent commands in this session. The examples below use `audiograb` directly -- substitute the `uv run` form if needed.

## $ARGUMENTS Handling

When invoked as `/find-song <query>`, the `$ARGUMENTS` value is the user's input. Determine intent:

- **Contains `http://` or `https://`** and contains `/playlist/` or `/sets/` --> Playlist Download workflow
- **Contains `http://` or `https://`** --> Single URL Download workflow
- **Otherwise** --> Search workflow

If the user also says "download" or "grab" alongside a non-URL query, use the Download from Search workflow (search first, then download the best or user-selected result).

## Workflow 1: Search

Run:

```bash
audiograb --json search "<query>"
```

### JSON Schema

```json
{
  "query": "string",
  "results": [
    {
      "title": "string",
      "artist": "string",
      "duration": 213,
      "platform": "youtube | spotify | soundcloud",
      "url": "string",
      "quality": "official | high | medium | low"
    }
  ]
}
```

### Presenting Results

Show a numbered list:

```
1. Never Gonna Give You Up - Rick Astley (3:33) [YouTube, official]
2. Never Gonna Give You Up - Rick Astley (3:32) [Spotify, official]
```

Format `duration` (seconds) as M:SS. Ask the user which track to download, or if they said "download the top result", auto-select number 1.

If results are empty, tell the user no results were found and suggest trying different search terms.

## Workflow 2: Download URL

Run:

```bash
audiograb --json grab "<url>"
```

### JSON Schema

```json
{
  "status": "success",
  "track": {
    "title": "string",
    "artist": "string",
    "album": "string | null",
    "duration": 213
  },
  "file": {
    "path": "/path/to/file.mp3",
    "size": 5120000
  },
  "timing": {
    "elapsed": 12.3
  },
  "errors": []
}
```

### Presenting Results

Report concisely:

- Track: title and artist
- File path
- File size in MB (divide bytes by 1048576, round to 1 decimal)
- Download time

If the `errors` array is non-empty, report each error. If `status` is not "success", report the failure.

## Workflow 3: Download from Search

Use this when the user wants to download a song by name (no URL provided).

1. Run the Search workflow
2. If the user said "download" or "grab", auto-select the top result. Otherwise, ask which to download.
3. Run the Download URL workflow with the selected result's `url`

## Workflow 4: Download Playlist

Run:

```bash
audiograb --json grab "<playlist-url>"
```

This handles Spotify playlist URLs (containing `/playlist/`).

### JSON Schema

```json
{
  "playlist": "string",
  "total": 10,
  "succeeded": 9,
  "failed": 1,
  "skipped": 0,
  "timing": {
    "elapsed": 120.5
  },
  "tracks": [
    {
      "title": "string",
      "artist": "string",
      "status": "success | failed | skipped",
      "file": "/path/to/file.mp3 | null",
      "error": "string | null",
      "elapsed": 12.1
    }
  ]
}
```

### Presenting Results

Summarize the batch:

- Playlist name
- Total / succeeded / failed / skipped counts
- Total elapsed time

If any tracks failed, list them with their error messages. Do NOT list every successful track individually -- large playlists would be too verbose. A summary like "9 of 10 tracks downloaded successfully" is enough.

## Output Guidelines

- Never dump raw JSON to the user
- Format durations as M:SS (e.g., 213 seconds = 3:33)
- Format file sizes as MB (bytes / 1048576, one decimal place)
- Keep responses concise -- the user wants the file, not a wall of text
- Use track title and artist as the primary identifiers
- For playlists, summarize rather than enumerate every track

## Error Handling

### Command not found

If `audiograb` is not found, try:

```bash
uv run --project ~/audiograb audiograb --json <command>
```

If that also fails, tell the user to install audiograb:

```bash
uv tool install ~/audiograb
# or
pip install ~/audiograb
```

### ffmpeg missing

If error output mentions "ffmpeg", tell the user:

```bash
brew install ffmpeg    # macOS
sudo apt install ffmpeg  # Linux
```

### Empty search results

Suggest trying different search terms or checking spelling. The search covers YouTube, Spotify (if configured), and SoundCloud.

### Spotify credential errors

If errors mention missing Spotify API credentials, tell the user to either:

1. Set environment variables: `SPOTIFY_CLIENT_ID` and `SPOTIFY_CLIENT_SECRET`
2. Or add credentials to `~/.config/audiograb/config.json`:

```json
{
  "spotify_client_id": "your_id",
  "spotify_client_secret": "your_secret"
}
```

Spotify search and Spotify URL downloads require these credentials. YouTube and SoundCloud work without them.

### Non-zero exit with no JSON

If the command exits with a non-zero code and stdout is empty or not valid JSON, report the raw stderr output to the user so they can diagnose the issue.
