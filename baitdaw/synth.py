"""Offline additive synth for OMF2 songs. Qt-free (numpy only).

Interpretation of the parts omf2.md leaves to the synthesizer:

* A waveform is a set of harmonic amplitudes (sine partials, index 0 = fundamental).
* Each track builds one cycle (per pitch) by applying its filters in order, starting
  from silence. Reading an invalid waveform index reads silence.
    - Additive : add waveform[wave]
    - Freq Mod : phase-modulate the running cycle with waveform[wave],
                 modulation index = data / 256
    - Low Pass : 2nd order magnitude roll-off at ``data`` Hz (wave unused)
    - Hi Pass  : 2nd order magnitude roll-off at ``data`` Hz (wave unused)
* ADSR is linear; release starts from whatever level the envelope reached when
  the note ended. Negative values clamp to 0.
* Mixed output is gain-staged and soft clipped (tanh).
"""

from __future__ import annotations

import numpy as np

from .omf import (FILTER_ADDITIVE, FILTER_FM, FILTER_HIGHPASS, FILTER_LOWPASS, Note, Song, Track)

SR = 44100
TABLE = 2048
MASTER_GAIN = 0.5
MAX_HZ = 0.45 * SR


def harmonic_table(amps) -> np.ndarray:
    """One cycle (TABLE samples) of sum(amp_k/255 * sin((k+1)*phase))."""
    spec = np.zeros(TABLE // 2 + 1, dtype=complex)
    n = min(len(amps), TABLE // 2 - 1)
    if n:
        a = np.asarray(amps[:n], dtype=float) / 255.0
        spec[1:n + 1] = -1j * a * TABLE / 2
    return np.fft.irfft(spec, TABLE)


def midi_hz(semitone: float, offset_cents: float = 0.0) -> float:
    return 440.0 * 2.0 ** ((semitone - 69) / 12.0 + offset_cents / 1200.0)


def build_cycle(song: Song, track: Track, hz: float) -> np.ndarray:
    cur = np.zeros(TABLE)
    idx = np.arange(TABLE) / TABLE
    for f in track.filters:
        valid = 0 <= f.wave < len(song.waves)
        w = harmonic_table(song.waves[f.wave]) if valid else np.zeros(TABLE)
        if f.type == FILTER_ADDITIVE:
            cur = cur + w
        elif f.type == FILTER_FM:
            pos = (idx + (f.data / 256.0) * w / (2 * np.pi)) % 1.0 * TABLE
            i0 = pos.astype(int) % TABLE
            fr = pos - np.floor(pos)
            cur = cur[i0] * (1 - fr) + cur[(i0 + 1) % TABLE] * fr
        elif f.type in (FILTER_LOWPASS, FILTER_HIGHPASS):
            spec = np.fft.rfft(cur)
            freqs = np.arange(len(spec)) * hz
            fc = max(1.0, float(f.data))
            with np.errstate(divide="ignore", invalid="ignore"):
                if f.type == FILTER_LOWPASS:
                    mag = 1.0 / np.sqrt(1.0 + (freqs / fc) ** 4)
                else:
                    mag = 1.0 / np.sqrt(1.0 + (fc / freqs) ** 4)
                    mag[0] = 0.0
            cur = np.fft.irfft(spec * mag, TABLE)
        # unknown filter types: ignored
    spec = np.fft.rfft(cur)  # band-limit so high notes do not alias
    spec[np.arange(len(spec)) * hz > MAX_HZ] = 0
    return np.fft.irfft(spec, TABLE)


def _envelope(track: Track, n_hold: int, n_rel: int) -> np.ndarray:
    a = max(0.0, float(np.nan_to_num(track.attack)))
    d = max(0.0, float(np.nan_to_num(track.decay)))
    s = max(0, min(255, track.sustain)) / 255.0
    t = np.arange(n_hold) / SR
    env = np.full(n_hold, s)
    dec = t < a + d
    if d > 0:
        env[dec] = 1.0 - (1.0 - s) * (t[dec] - a) / d
    else:
        env[dec] = s
    att = t < a
    env[att] = t[att] / a if a > 0 else 1.0
    env = np.clip(env, 0.0, 1.0)
    if n_rel <= 0:
        return env
    last = env[-1] if n_hold else 0.0
    rel = last * (1.0 - np.arange(n_rel) / n_rel)
    return np.concatenate([env, np.clip(rel, 0.0, 1.0)])


def _render_note(note: Note, track: Track, cycle: np.ndarray, hz: float, step_s: float):
    n_hold = int(round(note.length * step_s * SR))
    if n_hold <= 0:
        return None
    rel_s = max(0.0, float(np.nan_to_num(track.release)))
    n_rel = int(min(rel_s, 30.0) * SR)
    env = _envelope(track, n_hold, n_rel)
    ph = (hz * np.arange(len(env)) / SR) % 1.0 * TABLE
    i0 = ph.astype(int) % TABLE
    fr = ph - np.floor(ph)
    wave = cycle[i0] * (1 - fr) + cycle[(i0 + 1) % TABLE] * fr
    return wave * env * (note.velocity / 255.0)


def render(song: Song, tracks: list[int] | None = None) -> np.ndarray:
    """Render the song to float mono in [-1, 1]. ``tracks`` limits which tracks play."""
    step_s = song.step_seconds()
    which = range(len(song.tracks)) if tracks is None else tracks
    parts, end = [], 0
    for ti in which:
        track = song.tracks[ti]
        cache: dict[int, np.ndarray] = {}
        for note in track.notes:
            hz = midi_hz(note.semitone, song.offset)
            if hz > MAX_HZ or note.length <= 0:
                continue
            cycle = cache.get(note.semitone)
            if cycle is None:
                cycle = cache[note.semitone] = build_cycle(song, track, hz)
            snd = _render_note(note, track, cycle, hz, step_s)
            if snd is None:
                continue
            s0 = int(round(note.start * step_s * SR))
            parts.append((s0, snd))
            end = max(end, s0 + len(snd))
    buf = np.zeros(end + 1, dtype=np.float32)
    for s0, snd in parts:
        buf[s0:s0 + len(snd)] += snd.astype(np.float32)
    return np.tanh(buf * MASTER_GAIN).astype(np.float32)


def render_note(song: Song, track_index: int, semitone: int, velocity: int, seconds: float = 0.5) -> np.ndarray:
    """Preview of a single note on one track (for auditioning while editing)."""
    t = song.tracks[track_index]
    steps = max(1, int(round(seconds / song.step_seconds())))
    one = Track(t.attack, t.decay, t.sustain, t.release, t.filters, [Note(0, steps, semitone, velocity)])
    return render(Song(song.bpm, song.offset, song.waves, [one]))


def to_pcm16_stereo(mono: np.ndarray) -> bytes:
    pcm = (np.clip(mono, -1, 1) * 32767 * 0.9).astype("<i2")
    return np.repeat(pcm, 2).tobytes()


def to_pcm16_mono(mono: np.ndarray) -> bytes:
    return (np.clip(mono, -1, 1) * 32767 * 0.9).astype("<i2").tobytes()


def duration(song: Song) -> float:
    """Seconds until the last note (including release tail) has finished."""
    step_s = song.step_seconds()
    end = 0.0
    for t in song.tracks:
        rel = min(max(0.0, float(np.nan_to_num(t.release))), 30.0)
        for n in t.notes:
            if n.length > 0:
                end = max(end, (n.start + n.length) * step_s + rel)
    return end
