#!/usr/bin/env python3
"""
Synthesizes a clean, modern 28-second SaaS promotional soundtrack (44.1kHz stereo WAV)
tailored to Operix's 6-scene motion-design timeline:
- 0.0 - 4.5s: Minimal tension pulse + riser whoosh into Operix reveal
- 4.5 - 24.5s: Uplifting 116 BPM modern tech/SaaS groove (warm pads, sub bass, pluck arp, crisp hats)
- 24.5 - 28.0s: Warm resolving chord + clean fade-out
"""
import array
import math
import os
import random
import wave

SR = 44100
DURATION = 28.0
N_SAMPLES = int(SR * DURATION)
BPM = 116.0
BEAT_SEC = 60.0 / BPM

# Uplifting SaaS progression: F#m9 -> Dmaj7 -> Amaj7 -> E6 (each 4 beats = ~2.069s)
CHORDS = [
    [185.00, 220.00, 277.18, 329.63, 415.30],  # F#m9
    [146.83, 220.00, 277.18, 369.99, 440.00],  # Dmaj7
    [220.00, 277.18, 329.63, 415.30, 554.37],  # Amaj7
    [164.81, 207.65, 246.94, 329.63, 415.30],  # E6
]
BASS_NOTES = [92.50, 73.42, 110.00, 82.41]  # F#2, D2, A2, E2

# Scene transition chime timestamps
TRANSITIONS = [4.5, 8.5, 11.5, 14.2, 15.2, 19.8, 24.5]


def generate_audio(out_path: str):
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    left = [0.0] * N_SAMPLES
    right = [0.0] * N_SAMPLES
    rng = random.Random(42)

    two_pi = 2.0 * math.pi

    for i in range(N_SAMPLES):
        t = i / SR
        beat_pos = t / BEAT_SEC
        beat_idx = int(beat_pos)
        beat_frac = beat_pos - beat_idx
        bar_idx = (beat_idx // 4) % 4
        chord = CHORDS[bar_idx]
        bass_f = BASS_NOTES[bar_idx]

        l = 0.0
        r = 0.0

        # 1. Warm stereo synth pad (subtle in intro, lush from 4.5s onward)
        pad_gain = 0.08 if t < 4.5 else (0.16 if t < 26.2 else 0.16 * max(0.0, 1.0 - (t - 26.2) / 1.8))
        # Soft chord crossfade envelope per bar
        bar_frac = (beat_pos % 4.0) / 4.0
        pad_env = min(1.0, bar_frac * 8.0) * min(1.0, (1.0 - bar_frac) * 10.0 + 0.35)
        pad_l = 0.0
        pad_r = 0.0
        for idx, freq in enumerate(chord):
            # Slight stereo detune for lush SaaS polish
            s_l = math.sin(two_pi * freq * t) + 0.25 * math.sin(two_pi * freq * 2.0 * t)
            s_r = math.sin(two_pi * (freq * 1.003) * t + idx * 0.7) + 0.25 * math.sin(two_pi * (freq * 2.003) * t)
            pad_l += s_l
            pad_r += s_r
        l += (pad_l / len(chord)) * pad_gain * pad_env
        r += (pad_r / len(chord)) * pad_gain * pad_env

        # 2. Intro subtle heartbeat pulse (0.0 -> 4.3s)
        if t < 4.3:
            if beat_frac < 0.18:
                p_env = math.exp(-beat_frac * 24.0)
                sub = math.sin(two_pi * (68.0 - 20.0 * beat_frac) * t) * p_env * 0.28
                l += sub
                r += sub

        # 3. Riser whoosh into Operix reveal (3.75s -> 4.55s)
        if 3.75 <= t <= 4.55:
            rp = (t - 3.75) / 0.80
            whoosh = (rng.random() * 2.0 - 1.0) * (rp ** 2.2) * 0.22
            sweep = math.sin(two_pi * (220.0 + 660.0 * (rp ** 2)) * t) * (rp ** 1.8) * 0.14
            l += whoosh + sweep
            r += whoosh * 0.9 + sweep

        # 4. Main modern groove (4.5s -> 24.6s)
        if 4.5 <= t <= 24.6:
            # Soft punchy kick on beats 0, 1, 2, 3
            if beat_frac < 0.22:
                k_env = math.exp(-beat_frac * 22.0)
                k_freq = 52.0 + 95.0 * math.exp(-beat_frac * 38.0)
                kick = math.sin(two_pi * k_freq * beat_frac * BEAT_SEC) * k_env * 0.36
                l += kick
                r += kick

            # Warm sidechained sub bass
            sc = min(1.0, beat_frac * 4.0)
            bass = math.sin(two_pi * bass_f * t) * 0.20 * sc
            l += bass
            r += bass

            # Clean eighth-note pluck arpeggio
            eighth = (beat_pos * 2.0)
            e_idx = int(eighth)
            e_frac = eighth - e_idx
            arp_freq = chord[e_idx % len(chord)] * 2.0
            arp_env = math.exp(-e_frac * 9.5) * 0.11
            pan = 0.5 + 0.35 * math.sin(e_idx * 1.1)
            arp = (math.sin(two_pi * arp_freq * t) + 0.3 * math.sin(two_pi * arp_freq * 2.0 * t)) * arp_env
            l += arp * (1.0 - pan * 0.4)
            r += arp * (0.6 + pan * 0.4)

            # Crisp off-beat hi-hat
            if 0.48 <= beat_frac <= 0.58:
                hf = (beat_frac - 0.48) / 0.10
                hat = (rng.random() * 2.0 - 1.0) * math.exp(-hf * 16.0) * 0.08
                l += hat * 0.9
                r += hat * 1.1

        # 5. Scene transition chimes / pops
        for tr in TRANSITIONS:
            dt = t - tr
            if 0.0 <= dt < 0.38:
                c_env = math.exp(-dt * 12.0)
                chime = (
                    math.sin(two_pi * 880.0 * dt) * 0.55
                    + math.sin(two_pi * 1318.5 * dt) * 0.45
                ) * c_env * 0.14
                l += chime
                r += chime

        # Master fade-in (0.15s) and fade-out (1.3s)
        master = 1.0
        if t < 0.15:
            master = t / 0.15
        elif t > DURATION - 1.3:
            master = max(0.0, (DURATION - t) / 1.3)

        # Soft limiter (tanh)
        left[i] = math.tanh(l * master * 1.15)
        right[i] = math.tanh(r * master * 1.15)

    # Pack 16-bit PCM stereo
    pcm = array.array("h")
    for i in range(N_SAMPLES):
        pcm.append(int(max(-1.0, min(1.0, left[i])) * 32767))
        pcm.append(int(max(-1.0, min(1.0, right[i])) * 32767))

    with wave.open(out_path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())

    print(f"Generated audio: {out_path} ({os.path.getsize(out_path) / 1024:.1f} KB)")


if __name__ == "__main__":
    generate_audio("/home/antigravity/operix-promo-video/output/soundtrack.wav")
