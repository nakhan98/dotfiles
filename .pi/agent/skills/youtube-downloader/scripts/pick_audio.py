#!/usr/bin/env python3
"""Decide which of YouTube's two audio streams (Opus-251 vs AAC-140) is optimal.

Part of the youtube-downloader skill.  Normally invoked via best_audio.py, which
fetches and decodes the streams for you; this script assumes the decode is done.

Usage:
    uv run --with numpy --with scipy python3 pick_audio.py <DIR>

<DIR> must contain:
    opus.f32   mono raw float32, decoded at 48000 Hz   (format 251)
    aac.f32    mono raw float32, decoded at 44100 Hz   (format 140)

Produce them with:
    ffmpeg -i opus.webm -ac 1 -f f32le opus.f32     # do NOT resample
    ffmpeg -i aac.m4a   -ac 1 -f f32le aac.f32

The verdict rests on the cutoff/cliff test (section [1]); section [2] is
informational only and is known to give false positives -- see its note.

Section [1] now requires BOTH a matching -30 dB cutoff and a real cliff before
it will call the master band-limited; if the two disagree it prints
VERDICT: AMBIGUOUS and defers to scripts/noisefill_control.py, which measures
libopus's actual noise-fill floor on the track's own material.  A lone trigger
is no longer sufficient -- the old OR logic mis-picked AAC-140 on a
verified-real-content track (0.28 kHz delta tripped a 0.5 kHz tolerance while
the cliff was only +3.3 dB).
"""
import sys
import numpy as np
from scipy import signal

D = sys.argv[1] if len(sys.argv) > 1 else '.'
OF, AF = 48000, 44100
opus = np.fromfile(f'{D}/opus.f32', dtype='<f4')
aac  = np.fromfile(f'{D}/aac.f32',  dtype='<f4')
dur = len(opus) / OF


# ----------------------------------------------------------------- helpers
def psd_db(x, fs, n=16384):
    f, p = signal.welch(x, fs=fs, nperseg=n, noverlap=n//2, window='hann',
                        detrend='constant', scaling='density')
    ref = 10*np.log10(np.mean(p[(f >= 1000) & (f <= 4000)]))
    return f, 10*np.log10(p) - ref


def cutoff(f, d, th):
    i = np.where(d > th)[0]
    return f[i[-1]]/1000 if len(i) else 0.0


def band(f, d, lo, hi):
    m = (f >= lo) & (f < hi)
    return float(10*np.log10(np.mean(10**(d[m]/10))))


def env(x, fs, lo, hi):
    sos = signal.butter(4, (lo, hi), btype='band', fs=fs, output='sos')
    return np.abs(signal.sosfilt(sos, x))[::fs//100]


def corr(u, v):
    n = min(len(u), len(v))
    return float(np.corrcoef(u[:n], v[:n])[0, 1])


def cv(u):
    return float(np.std(u)/np.mean(u))


def peakiness(x, fs, lo, hi, n=32768):
    n = min(n, len(x)//4)
    f, p = signal.welch(x, fs=fs, nperseg=n, noverlap=n//2, window='hann',
                        detrend='constant', scaling='density')
    m = (f >= lo) & (f < hi)
    return float(10*np.log10(p[m]).max() - np.median(10*np.log10(p[m])))


fo, do = psd_db(opus, OF)
fa, da = psd_db(aac,  AF)

print(f"duration {dur:.0f}s | opus {len(opus)} @48k | aac {len(aac)} @44.1k\n")

# ------------------------------------------------------------- 1. spectra
print("SPECTRUM (dB re 1-4 kHz)")
print(f"{'kHz':>6} {'OPUS':>8} {'AAC':>8} {'diff':>7}")
for fq in [10, 12, 14, 15, 15.5, 16, 16.5, 17, 18, 19, 20]:
    io = np.argmin(abs(fo-fq*1000)); ia = np.argmin(abs(fa-fq*1000))
    print(f"{fq:>6.1f} {do[io]:>8.1f} {da[ia]:>8.1f} {do[io]-da[ia]:>7.1f}")

print("\nCUTOFFS")
op30, aa30 = cutoff(fo, do, -30), cutoff(fa, da, -30)
op40, aa40 = cutoff(fo, do, -40), cutoff(fa, da, -40)
for th in (-20, -30, -40):
    print(f"  {th:>4} dB : OPUS {cutoff(fo,do,th):>6.2f} kHz   AAC {cutoff(fa,da,th):>6.2f} kHz")

# ------------------------------------------------ 2. is the master capped?
# Two discriminators, both calibrated against a known control (the youtube-dl
# "Slowed + Reverb" track, whose master is capped at ~15.8 kHz):
#
#  (a) CUTOFF DELTA. A master-imposed cap appears as the SAME -30 dB cutoff in
#      BOTH streams (control delta = 0.00 kHz). Divergent cutoffs mean the AAC
#      encoder's own 15.8 kHz lowpass is the limiter, not the master.
#      NB: comparing against a fixed threshold instead (e.g. "both < 17 kHz")
#      is brittle -- it misjudged one track on a 0.02 kHz margin.
#
#  (b) CLIFF. Opus's noise-fill is weak: a MEASURED control (a known master
#      hard-capped at 16 kHz via 48k->32k->48k, re-encoded with libopus at
#      132k/160k) put noise-fill 53-64 dB below the local signal. So if the
#      master were capped, Opus would show a large drop across the AAC cutoff.
cliff = band(fo, do, 15000, 15600) - band(fo, do, 16200, 17000)
d30 = abs(op30 - aa30)
d40 = abs(op40 - aa40)

# BOTH signals must corroborate a cap; a lone trigger is not enough.
#   cliff      = does OPUS stop where AAC stops?  (the direct test)
#   cutoff delta = do both streams cross -30 dB at the same place? (a noisier
#                  proxy -- it tracks the music's natural rolloff, not just a cap)
# These were originally OR'd with a 0.5 kHz tolerance.  On a verified-real-content
# track that OR misfired: delta was 0.28 kHz (28x the 0.00 kHz control, so it
# passed the 0.5 tolerance) while the cliff was only +3.3 dB -- i.e. the direct
# test said NO CAP and the loose proxy overrode it, wrongly picking AAC-140.
# Requiring corroboration fixes that; disagreement is surfaced, not resolved.
CUTOFF_TOL, CLIFF_MIN = 0.25, 15.0
cutoff_same = d30 < CUTOFF_TOL
cliff_present = cliff > CLIFF_MIN
band_limited = cutoff_same and cliff_present
ambiguous = cutoff_same != cliff_present
print(f"\n[1] -30 dB cutoff: OPUS {op30:.2f} kHz | AAC {aa30:.2f} kHz | delta {d30:.2f} kHz")
print(f"    same cutoff (<{CUTOFF_TOL} kHz)? {cutoff_same}    (control delta = 0.00)")
print(f"    OPUS drop across AAC cutoff (15-15.6k -> 16.2-17k): {cliff:+.1f} dB")
print(f"    cliff present (>{CLIFF_MIN} dB)? {cliff_present}    (control = +37.7 dB)")
print(f"    => signals agree? {not ambiguous};  master band-limited? {band_limited}")
print(f"    -40 dB cutoff: OPUS {op40:.2f} kHz | AAC {aa40:.2f} kHz | delta {d40:.2f} kHz")
print(f"      AAC's own encoder lowpass sits at ~15.7-15.8 kHz. If AAC stops there")
print(f"      while OPUS runs far past it, the cap is AAC's, not the master's.")
print(f"\n[1b] noise-fill plausibility: local signal 15-15.6k = {band(fo,do,15000,15600):.1f} dB")
print(f"     MEASURED control: a 16 kHz-capped master re-encoded to opus at")
print(f"     132/160k puts noise-fill 53-64 dB below the local signal.")
print(f"     => predicted floor ~{band(fo,do,15000,15600)-58:.1f} dB,"
      f" but OPUS measures {band(fo,do,16200,17000):.1f} dB above 16.2k")
print(f"     NOTE: the 58 dB offset is a calibration from ONE control, not a")
print(f"     universal constant. Prefer [1]'s cutoff delta; treat this as a sanity check.")

# ------------------------------------- 3. is the opus HF music or synthetic?
W, w0 = 150*OF, 60*OF
if w0 + W > len(opus):
    W, w0 = len(opus)-OF, 0
o = opus[w0:w0+W]
a = aac[int(w0/OF*AF):int(w0/OF*AF)+int(W/OF*AF)]

eo_8  = env(o, OF, 8000, 12000)
eo_12 = env(o, OF, 12000, 15000)
eo_16 = env(o, OF, 16000, 20000)
cv16, cv12 = cv(eo_16), cv(eo_12)
c_16_12, c_12_8 = corr(eo_16, eo_12), corr(eo_12, eo_8)
pk16, pk12 = peakiness(o, OF, 16000, 18000), peakiness(o, OF, 12000, 15000)
pk_aac = peakiness(a, AF, 12000, 15000)

print(f"\n[2] OPUS 16-20k vs known-real content   (INFORMATIONAL -- see note)")
print(f"    envelope CV      16-20k {cv16:.3f}   12-15k(real) {cv12:.3f}   ratio {cv16/cv12:.2f}")
print(f"    co-variance     16-20k~12-15k {c_16_12:+.3f}   12-15k~8-12k(real~real) {c_12_8:+.3f}")
print(f"    fine peakiness  16-18k {pk16:.1f} dB   12-15k(real) {pk12:.1f} dB   aac-real {pk_aac:.1f} dB")

# ------------------------------------------------- 4. narrowband tone test
def find_tone(x, fs):
    n = min(131072, len(x)//4)
    f, p = signal.welch(x, fs=fs, nperseg=n, noverlap=n//2, window='hann',
                        detrend='constant', scaling='density')
    ref = 10*np.log10(np.mean(p[(f >= 1000) & (f <= 4000)]))
    d = 10*np.log10(p) - ref
    m = (f >= 15000) & (f <= 20000)
    ff, dd = f[m], d[m]
    best = None
    for i in range(2, len(dd)-2):
        if dd[i] > dd[i-1] and dd[i] >= dd[i+1]:
            w = (ff > ff[i]-300) & (ff < ff[i]+300)
            if dd[i] - np.median(dd[w]) > 10 and dd[i] > -45:
                if best is None or dd[i] > best[1]:
                    best = (ff[i], dd[i])
    return best


tone = find_tone(opus, OF)
if tone:
    fr, lv = tone
    # 5-second block RMS over the WHOLE file, for both the tone band and a
    # known-real band. The blocking matters: correlating raw 100 Hz envelopes
    # is dominated by fast noise and badly understates the relationship
    # (r=+0.31 vs r=+0.90 on this track). This mirrors the manual analysis.
    block = OF * 5
    yt = signal.sosfilt(signal.butter(4, (fr-100, fr+100), btype='band',
                                      fs=OF, output='sos'), opus)
    yr = signal.sosfilt(signal.butter(4, (12000, 15000), btype='band',
                                      fs=OF, output='sos'), opus)
    tr, rr = [], []
    for i in range(0, len(opus) - block, block):
        tr.append(np.sqrt(np.mean(yt[i:i+block]**2)))
        rr.append(np.sqrt(np.mean(yr[i:i+block]**2)))
    tr, rr = np.array(tr), np.array(rr)
    rc = float(np.corrcoef(tr, rr)[0, 1])
    spread = 20*np.log10(tr.max()/max(tr.min(), 1e-12))
    print(f"\n[3] narrowband tone in opus >15 kHz: {fr/1000:.2f} kHz at {lv:.1f} dB")
    print(f"    5s-block level vs real 12-15k band: r = {rc:+.2f}, spread {spread:.1f} dB")
    print(f"    (a constant encoder artifact would show r~0 and spread~0)")
else:
    rc = corr(eo_16, eo_12)
    spread = 20*np.log10(np.percentile(eo_16, 99)/max(np.percentile(eo_16, 1), 1e-12))
    print(f"\n[3] no narrowband tone found above 15 kHz")
    print(f"    broadband envelope tracking r = {rc:+.2f}, spread {spread:.1f} dB")

# ------------------------------------------------------------- 5. verdict
print("\n     ^ NOTE: test [2] is informational only. It false-positives on the")
print("       synthetic control (signal-shaped noise-fill mimics real content).")
print("       The verdict below uses the cutoff/cliff test [1].")
print("\n" + "="*62)
if ambiguous:
    print("VERDICT: AMBIGUOUS")
    print(f"  The two [1] signals disagree (cutoff_same={cutoff_same}, "
          f"cliff_present={cliff_present}).")
    print("  Do NOT guess from this report -- the cutoff delta is only a proxy and")
    print("  is known to misfire. Run the decisive control test instead, which")
    print("  measures libopus's real noise-fill floor on this exact material:")
    print("    uv run --with numpy --with scipy python3 scripts/noisefill_control.py \"URL\"")
elif band_limited:
    print("VERDICT: WINNER: AAC-140")
    print(f"  Master is capped near 16 kHz (cutoff delta {d30:.2f} kHz, cliff {cliff:+.1f} dB).")
    print("  Opus's extra HF is synthetic noise-fill, not master content.")
    print("  AAC's cleaner top end is preferable; difference is usually inaudible.")
else:
    print("VERDICT: WINNER: OPUS-251")
    print(f"  Cutoffs diverge by {d30:.2f} kHz and there is no cliff ({cliff:+.1f} dB),")
    print("  so the master's real content continues past the AAC encoder lowpass.")
    print("  AAC-140 discards it at ~15.8 kHz; Opus preserves it.")
print("="*62)
