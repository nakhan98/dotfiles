---
name: youtube-downloader
description: Downloads YouTube videos with subtitles, or extracts audio-only tracks at the highest quality available, using yt-dlp and cookies for authentication. Handles native, auto-generated, and translated subtitles (any language; English preferred), and selects the optimal audio stream (Opus vs AAC) per track. Saves to ~/tmp/Downloads/youtube/Video Clips. Use when asked to download a YouTube video, fetch the audio or song from a video, or rip a music track.
---

# YouTube Video Downloader

Downloads YouTube video + subtitles, or audio-only tracks, using yt-dlp with cookies for authentication.

## Choose the task

| Request | Go to |
|---|---|
| "download this video", subtitles wanted | [Video + subtitle workflow](#video--subtitle-workflow) |
| "download the audio", "rip this song", "grab the track" | [Audio-only workflow](#audio-only-workflow) |

Both share [Setup](#setup) and write to the same [output directory](#output-directory).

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

## Video + subtitle workflow

### Step 1 — Track progress
Keep an internal todo covering steps 2–5 and update it as you go. Do **not** create a todo file unless the user asks for one.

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

## Audio-only workflow

Use when only the audio is wanted — no video, no subtitles. This is the path for
"rip this song"/"download the audio" requests.

### Step A1 — Probe the formats

```bash
uv run --with "yt-dlp>=2026.08.19" --with "curl_cffi>=0.10,<0.16" yt-dlp \
  --cookies ~/tmp/Downloads/youtube/cookies.txt \
  --impersonate "Chrome-124" -F "[URL]"
```

Pick the stream in this order:

| Format | What it is | When to use |
|---|---|---|
| `141`, `258`, `327`, `774` | 256k AAC / premium tiers | If present — beats everything below |
| `251` | Opus ~132–160k, 48 kHz | **Default.** Correct for most tracks |
| `140` | AAC ~129k, 44.1 kHz | Only when verification (Step A5) says the master is capped |

### Step A2 — Download + losslessly remux

```bash
uv run --with "yt-dlp>=2026.08.19" --with "curl_cffi>=0.10,<0.16" yt-dlp \
  --cookies ~/tmp/Downloads/youtube/cookies.txt \
  -f 251 --no-playlist --impersonate "Chrome-124" \
  --remux-video opus --embed-metadata \
  -o "~/tmp/Downloads/youtube/Video Clips/%(title)s.%(ext)s" \
  "[YOUTUBE_URL]"
```

### Don't-do list (each of these cost real debugging time)

| Don't | Why |
|---|---|
| `--extract-audio` / `--audio-format m4a` | **Transcodes.** Destroys quality. `--remux-video opus` is a stream copy — bit-for-bit identical |
| `--embed-thumbnail` with Opus/WebM | Unsupported container; aborts postprocessing *after* the download has already completed |
| plain `ffmpeg -c:a copy` remux | Silently drops Matroska tags into Ogg comments. Use yt-dlp's `--remux-video opus --embed-metadata` |
| omitting `--no-playlist` | `list=RD…` / `&ra=m` radio URLs may pull the whole mix |

### Step A3 — Rename to ASCII

YouTube titles routinely contain Bengali/Devanagari script, emoji, and fullwidth
`｜` pipes. These break SCP/SMB/Windows shares and are painful to type. Rename to
something short and pure ASCII. Remix/cover series reuse the song title, so put the
distinguishing part in parentheses:

```
Song Title (Slowed + Reverb).opus
Song Title (Techno Mix).opus
```

Renaming changes neither audio nor tags. The embedded `title` tag keeps the full
original string, so players still display that unless you also trim it with
`mutagen`.

### Step A4 — Verify

```bash
ffprobe -v error -show_entries stream=codec_name,sample_rate,channels:format=format_name,duration,bit_rate \
  -of default=noprint_wrappers=1 "FILE"
```

Confirm codec / sample rate / duration and that tags survived:

```bash
uv run --with mutagen python3 -c "from mutagen.oggopus import OggOpus; print(dict(OggOpus('FILE').tags))"
```

### Step A5 — Optional: verifying that 251 is actually optimal

**Usually not worth it — the audible difference is negligible.** Opus was correct
on 4 of 5 tracks tested, and it is what Step A2 grabs by default. Run this only when
the master may be band-limited near 16 kHz and you care about the top octave.

```bash
uv run --with numpy --with scipy python3 scripts/best_audio.py "[URL]"
```

`best_audio.py` probes, downloads *both* streams, decodes them at their native
rates, runs `scripts/pick_audio.py`, and prints the verdict plus the exact command
to fetch the winner.

**The decision requires two independent signals to AGREE** (fixed 2026-12):

| Finding | Meaning | Prefer |
|---|---|---|
| Same −30 dB cutoff **and** a real cliff | The cap is in the **master**; Opus's HF is synthetic noise-fill | `140` (AAC — cleaner) |
| Different cutoffs **and** no cliff | The AAC encoder's own ~15.8 kHz lowpass is the limit | `251` (Opus) |
| The two disagree | No verdict — prints `AMBIGUOUS`; run the control test below | — |

- **cutoff delta** — do both streams cross −30 dB in the same place? (control
  measured 0.00 kHz; tolerance 0.25 kHz)
- **cliff** — does Opus stop where AAC stops? Measured as the drop from
  15–15.6 kHz to 16.2–17 kHz (control measured +37.7 dB; must exceed 15 dB)

The cliff is the **direct** test; the cutoff delta is a noisier proxy that partly
tracks the music's natural rolloff rather than a cap. These were originally OR'd
with a 0.5 kHz tolerance, which **misfired**: on a track with verifiably real HF
out to 20 kHz, a 0.28 kHz delta — 28× the control — tripped the loose tolerance and
overrode a +3.3 dB (i.e. *absent*) cliff, wrongly picking AAC. Hence: both must
corroborate, and disagreement is surfaced rather than resolved.

### If it prints AMBIGUOUS — the decisive test

```bash
uv run --with numpy --with scipy python3 scripts/noisefill_control.py "[URL]"
```

Settles the question directly instead of by proxy. Downloads 251, then builds a
control identical except for a **brickwall** lowpass at 13.5 kHz, and re-encodes it
with libopus at the same bitrate. Anything above the test band in the control is, by
construction, the encoder's own noise-fill on this exact material at this exact rate.

Implement the brickwall with a long Kaiser FIR. There is no `ffmpeg brickwall`
filter, and reaching for a resample instead (48k→32k→48k) leaves real signal leaking
through the transition band — that inflates the measured floor by tens of dB, which
is enough to mask the answer entirely.

It gates on the cliff, because **the fill floor is not a universal constant** — it
tracks the coded band energy, so it measures ~15 dB higher in a real encode than in
a brickwalled control, which by definition has no HF to work with:

| Track | cliff | excess over floor | verdict |
|---|---|---|---|
| A (capped master) | +37.7 dB | +29.8 dB | → `140` |
| B (real HF) | +3.3 dB | +82.4 dB | → `251` |

The *excess* alone does not separate those two — a threshold between +29.8 and
+82.4 would be tuned on two samples. The cliff separates them by 34 dB and needs no
calibration at all.

### Caveats, learned the hard way
- The `[2]` "envelope statistics" block is **informational only** — it gives false
  positives, because Opus noise-fill is signal-shaped and mimics real content.
- The `[1b]` "noise-fill 53–64 dB below the local signal" figure is a calibration
  from **one** control and does **not** generalize — on one tested track the
  real floor sat ~85 dB below. Treat `[1b]` as a sanity check, never a tiebreaker.
- Comparing 251 against a lower-bitrate Opus stream (`250`) is **inconclusive** — low
  correlation at low levels is equally expected for real, weakly-coded content.
- **Same song ≠ same answer.** Two different uploads of the *same song* legitimately
  needed *different* formats. Never carry a verdict over between uploads — re-run the
  check per URL.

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

Audio-only output (rename to short ASCII — see Step A3):

```
~/tmp/Downloads/youtube/Video Clips/Song Title (Techno Mix).opus        # format 251, stream-copied
~/tmp/Downloads/youtube/Video Clips/Song Title (Slowed + Reverb).m4a    # format 140, when the master is capped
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
| `Postprocessing: Supported filetypes for thumbnail embedding are…` | `--embed-thumbnail` doesn't work with Opus/WebM. Drop it, or use `-f 140` (.m4a), which does support it |
| Tags missing after a manual `ffmpeg` remux | ffmpeg won't map Matroska tags into Ogg. Re-run via yt-dlp with `--remux-video opus --embed-metadata` |
| Audio download produces a smaller file than a re-encode would | Expected — it's a stream copy. If you wanted a bigger file you'd be transcoding, which is lossy |

## Notes

- Uses cookies at `~/tmp/Downloads/youtube/cookies.txt` for authentication
- Language code specificity matters: `en-bn` means translated-to-English from Bangla source; `bn-orig` means Bangla as-spoken auto-captions
- One video per invocation — invoke the skill separately for batch downloads
- Verify yt-dlp version first if downloads fail with 403: `uv run --with "yt-dlp>=2026.08.19" --with "curl_cffi>=0.10,<0.16" yt-dlp --version`
