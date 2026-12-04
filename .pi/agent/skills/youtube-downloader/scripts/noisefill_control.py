#!/usr/bin/env python3
"""Decisive test: is the Opus-251 HF above ~16 kHz real content or noise-fill?

Usage:
    uv run --with numpy --with scipy python3 noisefill_control.py <URL> [WORKDIR]

WHY THIS EXISTS
    pick_audio.py's cutoff/cliff test is a heuristic and sometimes prints
    VERDICT: AMBIGUOUS.  This script answers the underlying question directly
    instead of by proxy: download the real 251 stream, then build a control
    that is IDENTICAL except that it is guaranteed to contain nothing above a
    brickwall cutoff.  Re-encode that control with libopus at the same bitrate
    and decode it.  Whatever appears above the test band in the control is, by
    construction, the encoder's own noise-fill on this exact material at this
    exact bitrate.

    If the real stream sits far above that floor, its HF is unlikely to be
    fabricated; if it ALSO fails to drop where the real content ends, the HF is
    real content that AAC-140 (whose encoder lowpasses at ~15.8 kHz) discards.

WHY A BRICKWALL
    Lowpassing by resampling (48k->32k->48k) leaves real signal leaking through
    the transition band, which contaminates the control and inflates the
    apparent fill floor by tens of dB -- enough to mask the answer.  A long
    Kaiser-windowed FIR (zero-phase via filtfilt) puts the stopband ~140 dB
    down, so the floor measured is genuine fill.

CAVEAT
    The fill floor is NOT a universal constant: it tracks the coded band energy,
    so it is ~15 dB higher in a real encode than in a brickwalled control (which
    by construction has no HF for the encoder to work with).  Measured here:

        track A  cliff +37.7 dB   excess  +29.8 dB  -> master capped, HF synthetic
        track B  cliff  +3.3 dB   excess  +84.6 dB  -> HF real, AAC discards it

    So the excess alone does not separate them; the CLIFF does, and it needs no
    calibration at all.  The verdict therefore gates on the cliff and uses the
    control only as confirmation.  A lone excess is not trusted.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

import numpy as np
from scipy import signal
import scipy.io.wavfile as wavfile

COOKIES = os.path.expanduser('~/tmp/Downloads/youtube/cookies.txt')
IMPERSONATE = 'Chrome-124'
BRICKWALL_HZ = 13500     # stopband well below the 16.2-17 kHz test band
TEST_LO = (16200, 17000)     # the band under test
REF_BAND = (15000, 15600)    # top of the real content -> the cliff reference
REAL_MIN_EXCESS_DB = 55.0    # above this, fabricated HF is implausible
CLIFF_MIN_DB = 15.0          # above this, opus stops where AAC stops

YTDLP = ['uv', 'run',
         '--with', 'yt-dlp>=2026.08.19',
         '--with', 'curl_cffi>=0.10,<0.16',
         'yt-dlp', '--cookies', COOKIES, '--impersonate', IMPERSONATE]


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def psd_db(x, fs):
    f, p = signal.welch(x, fs=fs, nperseg=16384, noverlap=8192,
                        window='hann', detrend='constant', scaling='density')
    ref = 10 * np.log10(np.mean(p[(f >= 1000) & (f <= 4000)]))
    return f, 10 * np.log10(p) - ref


def band(P, lo, hi):
    f, d = P
    m = (f >= lo) & (f < hi)
    return float(10 * np.log10(np.mean(10 ** (d[m] / 10))))


def ffprobe_bitrate(path):
    r = run(['ffprobe', '-v', 'error', '-show_entries', 'format=bit_rate',
             '-of', 'default=noprint_wrappers=1:nokey=1', path])
    try:
        return int(r.stdout.strip())
    except ValueError:
        return 0


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    url = sys.argv[1]
    keep = len(sys.argv) > 2
    work = sys.argv[2] if keep else tempfile.mkdtemp(prefix='noisefill-')
    os.makedirs(work, exist_ok=True)
    print(f"workdir: {work}\n")

    # ---- probe: we need 251, and the real bitrate to match the control
    listing = run(YTDLP + ['-F', url])
    ids = set()
    for line in listing.stdout.splitlines():
        m = re.match(r'\s*(\d+)\s+\S+', line)
        if m and 'audio only' in line:
            ids.add(m.group(1))
    if '251' not in ids:
        print(f"format 251 not offered (have: {sorted(ids) or 'none'}) - "
              f"nothing to compare.")
        return 3

    real = os.path.join(work, 'real.opus')
    if not os.path.exists(real):
        print("--- fetching real format 251")
        r = run(YTDLP + ['-f', '251', '--no-playlist', '--remux-video', 'opus',
                         '-o', os.path.join(work, 'real.%(ext)s'), url])
        if r.returncode != 0:
            print("    download failed:\n" + r.stderr[-800:])
            return 3
    rate = ffprobe_bitrate(real)
    print(f"    real stream bitrate: {rate/1000:.1f} kbps\n")

    # ---- decode real to stereo f32 wav, brickwall it, re-encode at same rate
    st = os.path.join(work, 'st.wav')
    if not os.path.exists(st):
        print("--- decoding + brickwalling")
        if run(['ffmpeg', '-y', '-v', 'error', '-i', real, '-ac', '2',
                '-c:a', 'pcm_f32le', st]).returncode != 0:
            print("    ffmpeg decode failed")
            return 3
    sr, x = wavfile.read(st)
    taps = signal.firwin(8193, BRICKWALL_HZ, fs=sr, window=('kaiser', 12))
    y = signal.filtfilt(taps, 1.0, x.astype('float64'), axis=0).astype('float32')
    brick = os.path.join(work, 'brick.wav')
    wavfile.write(brick, sr, y)
    print(f"    brickwall at {BRICKWALL_HZ/1000:.1f} kHz "
          f"(stopband ~140 dB down)")

    ctl = os.path.join(work, 'control.opus')
    if not os.path.exists(ctl):
        r = run(['ffmpeg', '-y', '-v', 'error', '-i', brick,
                 '-c:a', 'libopus', '-b:a', f'{max(rate//1000, 32)}k', ctl])
        if r.returncode != 0:
            print("    libopus encode failed:\n" + r.stderr[-800:])
            return 3
    print(f"    re-encoded control at {rate/1000:.1f} kbps (same as real)\n")

    # ---- decode both to mono f32 @48k
    files = {'REAL 251': real, 'CONTROL (brickwalled)': ctl}
    P, Ppre = {}, None
    for name, path in files.items():
        raw = os.path.join(work, name.split()[0].lower() + '.f32')
        if not os.path.exists(raw):
            if run(['ffmpeg', '-y', '-v', 'error', '-i', path, '-ac', '1',
                    '-f', 'f32le', raw]).returncode != 0:
                print(f"    decode failed for {name}")
                return 3
        P[name] = psd_db(np.fromfile(raw, dtype='<f4'), 48000)
    rawpre = os.path.join(work, 'brickpre.f32')
    if not os.path.exists(rawpre):
        run(['ffmpeg', '-y', '-v', 'error', '-i', brick, '-ac', '1',
             '-f', 'f32le', rawpre])
    Ppre = psd_db(np.fromfile(rawpre, dtype='<f4'), 48000)

    # ---- report
    print(f"{'band (kHz)':>16} {'REAL 251':>10} {'CONTROL':>10} "
          f"{'excess':>9} {'brickwall input':>16}")
    rows = [TEST_LO, (17000, 20000)]
    excess = {}
    for lo, hi in rows:
        r_ = band(P['REAL 251'], lo, hi)
        c_ = band(P['CONTROL (brickwalled)'], lo, hi)
        p_ = band(Ppre, lo, hi)
        excess[(lo, hi)] = r_ - c_
        print(f"{lo/1000:>7.1f}-{hi/1000:<7.1f} {r_:>10.1f} {c_:>10.1f} "
              f"{r_-c_:>+9.1f} {p_:>16.1f}")

    lo_e, hi_e = TEST_LO
    pre, post = band(Ppre, lo_e, hi_e), band(P['CONTROL (brickwalled)'], lo_e, hi_e)
    real_hf = band(P['REAL 251'], lo_e, hi_e)
    real_top = band(P['REAL 251'], *REF_BAND)
    cliff = real_top - real_hf
    exc = excess[TEST_LO]
    print(f"\nlibopus noise-fill added by the encoder itself: {post-pre:+.1f} dB")
    print(f"  (floor {post:+.1f} dB at {lo_e/1000:.1f}-{hi_e/1000:.1f} kHz vs "
          f"input {pre:+.1f} dB)")
    print(f"\n[cliff] real content at {REF_BAND[0]/1000:.1f}-{REF_BAND[1]/1000:.1f} kHz "
          f"= {real_top:+.1f} dB")
    print(f"        real content at {lo_e/1000:.1f}-{hi_e/1000:.1f} kHz "
          f"= {real_hf:+.1f} dB")
    print(f"        drop across the boundary = {cliff:+.1f} dB")

    synthetic = cliff > CLIFF_MIN_DB
    real = exc > REAL_MIN_EXCESS_DB
    print("\n" + "=" * 62)
    if synthetic and not real:
        print("VERDICT: NOISE-FILL - use AAC-140")
        print(f"  Opus drops {cliff:+.1f} dB across the boundary, i.e. it stops right")
        print("  where AAC stops, so its remaining HF is synthetic fill.")
        print("  AAC-140's cleaner top end is preferable; difference is inaudible.")
    elif real and not synthetic:
        print("VERDICT: REAL CONTENT - use OPUS-251")
        print(f"  Opus does NOT stop at the boundary (drop only {cliff:+.1f} dB) and its")
        print(f"  HF sits {exc:+.1f} dB above the noise-fill floor this encoder")
        print("  produces on this material -- far too much to be fabricated.")
        print("  AAC-140's ~15.8 kHz lowpass is discarding real content.")
    else:
        print("VERDICT: INCONCLUSIVE")
        print(f"  cliff {cliff:+.1f} dB (cap if >{CLIFF_MIN_DB:.0f}) and excess "
              f"{exc:+.1f} dB (real if >{REAL_MIN_EXCESS_DB:.0f}) disagree.")
        print("  Audible difference is negligible; prefer OPUS-251 as the safer")
        print("  archive, or listen and decide.")
    print("=" * 62)

    if not keep:
        shutil.rmtree(work, ignore_errors=True)
        print(f"\n(cleaned {work}; pass a WORKDIR to keep it)")
    return 0


if __name__ == '__main__':
    sys.exit(main())
