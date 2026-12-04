#!/usr/bin/env python3
"""Fetch both of YouTube's audio streams for a video and report which is optimal.

Usage:
    uv run --with numpy --with scipy python3 best_audio.py <URL> [WORKDIR]

Probes the format list, downloads Opus-251 and AAC-140 into WORKDIR (default: a
fresh temp dir), decodes both to raw mono float32 at their NATIVE sample rates,
runs pick_audio.py, then prints the yt-dlp command to fetch the winner.

This is the OPTIONAL verification path. For ordinary audio downloads just grab
format 251 directly -- see SKILL.md. Run this only when the master may be
band-limited near 16 kHz and you want to know whether 140 would be cleaner.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

COOKIES = os.path.expanduser('~/tmp/Downloads/youtube/cookies.txt')
OUTDIR = os.path.expanduser('~/tmp/Downloads/youtube/Video Clips')
IMPERSONATE = 'Chrome-124'
HERE = os.path.dirname(os.path.abspath(__file__))

YTDLP = ['uv', 'run',
         '--with', 'yt-dlp>=2026.08.19',
         '--with', 'curl_cffi>=0.10,<0.16',
         'yt-dlp', '--cookies', COOKIES, '--impersonate', IMPERSONATE]

# audio tiers that beat 251/140 outright if YouTube happens to offer them
HIGHER = {'141': '256k AAC', '258': 'AAC (premium)', '327': 'AAC (premium)',
          '774': 'Opus (premium)'}


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    url = sys.argv[1]
    keep = len(sys.argv) > 2
    work = sys.argv[2] if keep else tempfile.mkdtemp(prefix='bestaac-')
    os.makedirs(work, exist_ok=True)

    title = run(YTDLP + ['--print', '%(title)s', '--skip-download', url])
    title = title.stdout.strip().splitlines()[-1] if title.stdout.strip() else '(unknown)'
    print(f"title: {title}\nworkdir: {work}\n")

    listing = run(YTDLP + ['-F', url])
    if listing.returncode != 0:
        print("format probe failed:\n" + listing.stderr[-1500:])
        return 3

    ids = {}
    for line in listing.stdout.splitlines():
        if 'audio only' in line and not line.lstrip().startswith(('ID', '-')):
            m = re.match(r'\s*(\d+)\s+(\S+)', line)
            if m:
                ids[m.group(1)] = m.group(2)
    print("audio formats offered: " + (', '.join(sorted(ids)) or 'none'))

    present = HIGHER.keys() & ids.keys()
    if present:
        print(f"\n*** HIGHER TIER AVAILABLE: {', '.join(sorted(present))} "
              f"({', '.join(HIGHER[p] for p in sorted(present))})")
        print("    This beats both 251 and 140 -- download it instead:")
        for p in sorted(present):
            print(f'      -f {p}')
        return 0

    have = {'251', '140'} & ids.keys()
    if have != {'251', '140'}:
        print(f"\nonly {sorted(have)} offered - cannot compare 251 vs 140.")
        return 3

    # ---- fetch both candidates
    for fid, stem, f32 in (('251', 'opus', 'opus.f32'), ('140', 'aac', 'aac.f32')):
        print(f"\n--- fetching format {fid}")
        r = run(YTDLP + ['-f', fid, '--no-playlist',
                         '-o', os.path.join(work, stem + '.%(ext)s'), url])
        if r.returncode != 0:
            print(f"    download failed:\n{r.stderr[-800:]}")
            return 3
        # distinct stems, so this can't pick up the other stream by mistake
        src = next((os.path.join(work, f) for f in sorted(os.listdir(work))
                    if f.startswith(stem + '.') and not f.endswith('.f32')), None)
        if src is None:
            print(f"    could not locate the downloaded file for format {fid}")
            return 3
        print(f"    decoded -> {f32}")
        r = run(['ffmpeg', '-y', '-v', 'error', '-i', src,
                 '-ac', '1', '-f', 'f32le', os.path.join(work, f32)])
        if r.returncode != 0:
            print(f"    ffmpeg failed:\n{r.stderr[-800:]}")
            return 3

    # ---- verdict
    print()
    r = run([sys.executable, os.path.join(HERE, 'pick_audio.py'), work])
    print(r.stdout or r.stderr)

    if 'VERDICT: AMBIGUOUS' in r.stdout:
        print("\n*** pick_audio.py declined to decide: its cutoff delta and cliff")
        print("    signals disagree, and guessing from a proxy is what made the old")
        print("    OR logic pick the wrong stream.  Run the decisive control test:")
        print()
        print('      uv run --with numpy --with scipy python3 \\')
        print(f'        "{os.path.join(HERE, "noisefill_control.py")}" "{url}"')
        if not keep:
            shutil.rmtree(work, ignore_errors=True)
            print(f"\n(cleaned {work})")
        return 4

    winner = 'AAC-140 (.m4a)' if 'WINNER: AAC' in r.stdout else 'OPUS-251 (.opus)'
    fid = '140' if 'AAC' in winner else '251'
    ext = 'm4a' if fid == '140' else 'opus'
    remux = [] if ext == 'm4a' else ['--remux-video', 'opus']

    print(f"\nwinner: {winner}")
    print("fetch it with:\n")
    print("  uv run --with \"yt-dlp>=2026.08.19\" --with \"curl_cffi>=0.10,<0.16\" yt-dlp \\")
    print(f"    --cookies {COOKIES} \\")
    print(f"    -f {fid} --no-playlist --impersonate \"{IMPERSONATE}\" \\")
    print(f"    {' '.join(remux + ['--embed-metadata']) if remux else '--embed-metadata'} \\")
    print(f"    -o \"{OUTDIR}/%(title)s.%(ext)s\"")
    print(f"    \"{url}\"")
    print("\nThen rename to a short ASCII name (see SKILL.md: Step A3).")

    if not keep:
        shutil.rmtree(work, ignore_errors=True)
        print(f"\n(cleaned {work}; pass a WORKDIR to keep it)")
    return 0


if __name__ == '__main__':
    sys.exit(main())
