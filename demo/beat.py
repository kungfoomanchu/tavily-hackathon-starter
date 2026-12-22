"""Synthesize a 120 BPM backing beat (kick, clap, hi-hats, bass, chord stabs) as a WAV.

Written from scratch with numpy, so there is nothing to license.

    uv run --with numpy python demo/beat.py <seconds> [out.wav]
"""
import sys
import wave

import numpy as np

SR = 44100
BPM = 120


def main(dur: float, path: str) -> None:
    n_total = int(SR * dur)
    beat = 60 / BPM
    out = np.zeros(n_total)
    rng = np.random.default_rng(7)

    def add(sig, t, g=1.0):
        i = int(t * SR)
        j = min(n_total, i + len(sig))
        if i < n_total:
            out[i:j] += g * sig[: j - i]

    def env(n, a=0.002, d=0.2):
        t = np.arange(n) / SR
        return np.minimum(1, t / a) * np.exp(-t / d)

    def kick():
        n = int(0.45 * SR)
        t = np.arange(n) / SR
        f = 45 + 110 * np.exp(-t / 0.04)
        return np.sin(2 * np.pi * np.cumsum(f) / SR) * env(n, 0.001, 0.18)

    def clap():
        n = int(0.25 * SR)
        t = np.arange(n) / SR
        x = rng.standard_normal(n)
        e = sum(np.exp(-np.maximum(0, t - o) / 0.012) * (t >= o) for o in (0, 0.01, 0.02)) * 0.5
        e = e + env(n, 0.001, 0.07)
        x = np.convolve(np.diff(x, prepend=0), np.ones(6) / 6, "same")
        return x * e * 0.6

    def hat(open_=False):
        n = int((0.18 if open_ else 0.05) * SR)
        x = np.diff(rng.standard_normal(n + 1))
        return x * env(n, 0.0005, 0.06 if open_ else 0.015) * 0.25

    def bass(freq, length):
        n = int(length * SR)
        t = np.arange(n) / SR
        s = np.sign(np.sin(2 * np.pi * freq * t)) * 0.4 + np.sin(2 * np.pi * freq * t)
        s = np.convolve(s, np.ones(20) / 20, "same")
        return s * env(n, 0.005, length * 0.6) * 0.35

    def chord(freqs, length):
        n = int(length * SR)
        t = np.arange(n) / SR
        s = sum(np.sin(2 * np.pi * f * t) + 0.3 * np.sin(2 * np.pi * 2 * f * t) for f in freqs) / len(freqs)
        return s * env(n, 0.01, 0.12) * 0.18

    # Am F C G, one bar each
    prog = [(55.0, [220, 261.6, 329.6]), (43.65, [174.6, 220, 261.6]),
            (65.41, [196, 261.6, 329.6]), (49.0, [196, 246.9, 293.7])]
    for b in range(int(dur / beat) + 1):
        t = b * beat
        root, ch = prog[(b // 4) % 4]
        full = b >= 8  # first two bars are lighter, under the title card
        add(kick(), t, 1.0 if full or b % 2 == 0 else 0)
        if full and b % 2 == 1:
            add(clap(), t)
        for k in range(2):
            add(hat(open_=(k == 1 and full)), t + k * beat / 2, 1.0 if k == 1 else 0.6)
        if full:
            for k in range(4):
                add(hat(), t + k * beat / 4, 0.35)
        add(bass(root, beat * 0.45), t + beat / 2)
        if b % 4 in (0, 2):
            add(bass(root * 2 if b % 4 == 2 else root, beat * 0.4), t)
        if full and b % 2 == 0:
            add(chord(ch, beat * 0.4), t + beat * 0.5)

    fi, fo = int(0.3 * SR), int(2.5 * SR)
    out[:fi] *= np.linspace(0, 1, fi)
    out[-fo:] *= np.linspace(1, 0, fo) ** 1.5
    out = np.tanh(out * 1.2)
    out = out / np.abs(out).max() * 0.85

    pcm = (out * 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(np.stack([pcm, pcm], 1).tobytes())
    print("wrote", path, f"{dur:.2f}s")


if __name__ == "__main__":
    main(float(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else "beat.wav")
