---
name: youtube-downloader
description: Downloads YouTube videos with subtitles in the best available language using yt-dlp and cookies for authentication. Handles native, auto-generated, and translated subtitles (any language; English preferred). Saves to ~/tmp/Downloads/youtube/Video Clips. Use when asked to download a YouTube video.
---

# YouTube Video Downloader

Downloads a YouTube video with subtitles using yt-dlp with cookies for authentication.

## Setup

Ensure a cookies file exists at `~/tmp/Downloads/youtube/cookies.txt`. To use a **recent** yt-dlp with proper impersonation support (needed to avoid YouTube 403s), run via `uv run`:

```bash
uv run --with "yt-dlp>=2026.08.19" --with "curl_cffi>=0.10,<0.16" yt-dlp ...
```

**Version requirements (critical — verified 2026-08-22):**
- `yt-dlp >= 2026.08.19` — older versions (e.g. `2026.07.04`) fail all DASH-format downloads (720p and up) with `HTTP Error 403: Forbidden` on the `android_vr` client. This was the fix for [yt-dlp issue #17456](https://github.com/yt-dlp/yt-dlp/issues/17456).
- `curl_cffi` in range `0.10.x – 0.15.x` — version `0.16+` is rejected by yt-dlp (`networking/_curlcffi.py`). Pinning `<0.16` enables `--impersonate`.
- Always pass `--impersonate "Chrome-124"` (or another listed target) to the download command.

Prefer `uv run` over the system `yt-dlp`/`pip install`, which may be stale (e.g. Arch's `python-yt-dlp` on 2026.07.04 hit the 403 bug).

## Usage

Provide a YouTube URL and a preferred subtitle language (default English). The skill will:
1. Check available subtitles / captions
2. Pick the best available language option
3. Download video + subtitles
4. Confirm output files

## Output Directory

All downloads go to: `~/tmp/Downloads/youtube/Video Clips`

## Instructions

### Step 1 — Create Task List
Use the TodoWrite tool to create and track subtasks for steps 2–5, marking each `in_progress` when starting and `completed` when done.

### Step 2 — Check Available Subtitles
```bash
uv run --with "yt-dlp>=2026.08.19" --with "curl_cffi>=0.10,<0.16" yt-dlp --list-subs "[URL]"
```

Identify subtitle options:
- **Manual subtitles:** listed under "Available subtitles" (e.g., `en`)
- **Auto-generated captions:** listed under "Available automatic captions"
  - Plain code = Google-translated auto-caption (e.g., `en` = English auto-translated)
  - `-orig` suffix = the audio language as spoken, auto-captioned (e.g., `bn-orig` = Bangla original)
- **Any language code works** — ask the user what language they want if not English.

### Step 3 — Determine Subtitle Language Code

**Priority order (English default):**
1. Native/manual English (`en`)
2. Auto-generated English (`en`)
3. Translated English (`en-XX`)
4. User-specified language (e.g. `bn-orig` for Bangla original audio)

If the video has no manual subtitles, use `--write-auto-subs` in Step 4 (auto-captions only; manual subs won't be duplicated).

If multiple options exist or it's unclear, ask the user:
> "Multiple subtitle options found: [list]. Which would you prefer?"

### Step 4 — Download Video + Subtitles

```bash
uv run --with "yt-dlp>=2026.08.19" --with "curl_cffi>=0.10,<0.16" yt-dlp \
       --cookies ~/tmp/Downloads/youtube/cookies.txt \
       -f "[QUALITY_SPEC]" \
       --write-auto-subs \
       --sub-lang [LANG_CODE] \
       --sub-format srt \
       --convert-subs srt \
       --impersonate "Chrome-124" \
       --output "~/tmp/Downloads/youtube/Video Clips/%(title)s.%(ext)s" \
       "[YOUTUBE_URL]"
```

**Quality spec** (ask user if unsure — HD = `136+140` for 720p; `137+140` for 1080p; 4K available as `401+140`):
- `-f "136+140"` → 720p H.264 mp4 + m4a audio
- `-f "137+140"` → 1080p H.264 mp4 + m4a audio
- `-f "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b"` → best available mp4
- Note: `-f "18"` (360p) is a single combined file; higher res are DASH (video+audio merged by ffmpeg)

**Timeout:** 1800000 ms (30 minutes) to handle large files. 1080p natoks are often 1–2 GB — warn user of size.

Also share the command with the user so they can run it manually in another shell if preferred.

### Step 5 — Verify & Report

- Confirm both video and subtitle files exist in `~/tmp/Downloads/youtube/Video Clips`
- Report final filenames to the user
- Report any issues encountered

## Optional: Translate Subtitles (WIP — quality caveats)

If asked to translate subtitles (e.g. Bengali → English), use `deep_translator` via `uv run`:

```bash
uv run --with deep_translator python3 translate_subs.py "[INPUT.srt]"
```

**⚠️ WIP — machine translation is substandard for this content.** Google Translate output is functional but loses flavor: Bangla natok dialog includes slang, humor, cultural references, informal register, and partially-intelligible auto-caption errors that MT garbles further. It's fine for gisting, NOT for polished viewing. If the user needs quality subs, recommend a human reviewer or a paid translation service. Do not claim the output is high quality.

For filename clarity, rename output to match the video stem so players auto-load subs (e.g. `[Title] (1080p).mp4` ↔ `[Title] (1080p).srt`).

## Expected Output

```
~/tmp/Downloads/youtube/Video Clips/[Title] (1080p).mp4
~/tmp/Downloads/youtube/Video Clips/[Title] (1080p).bn-orig.srt    # e.g. Bangla original
~/tmp/Downloads/youtube/Video Clips/[Title] (1080p).en.srt         # translated English (WIP)
~/tmp/Downloads/youtube/Video Clips/[Title] (1080p).srt            # renamed to match video stem
```

## Error Handling

| Error | Action |
|-------|--------|
| HTTP Error 403 on download (DASH formats) | Ensure `yt-dlp>=2026.08.19` + `curl_cffi<0.16` + `--impersonate`; check [issue #17456](https://github.com/yt-dlp/yt-dlp/issues/17456) for updates |
| "no impersonate target is available" | Pin `curl_cffi>=0.10,<0.16` (0.16+ is rejected); verify with `--list-impersonate-targets` |
| Rate limiting (HTTP 429) | Report that cookies didn't bypass the limit; suggest waiting |
| No subtitles in desired language | Report available languages; ask user if they want a different language |
| Download timeout | Report progress %; provide manual command |
| Large files (>500 MB) | Inform user of size and estimated download time |

## Notes

- Uses cookies at `~/tmp/Downloads/youtube/cookies.txt` for authentication
- Language code specificity matters: `en-bn` means translated-to-English from Bangla source; `bn-orig` means Bangla as-spoken auto-captions
- One video per invocation — invoke the skill separately for batch downloads
- Verify yt-dlp version first if downloads fail with 403: `uv run --with "yt-dlp>=2026.08.19" --with "curl_cffi>=0.10,<0.16" yt-dlp --version`
