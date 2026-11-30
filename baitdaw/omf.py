"""OMF2 reader/writer. Implements omf2.md. Qt-free."""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

MAGIC = b"OMF2"
STEPS_PER_BEAT = 4

FILTER_ADDITIVE, FILTER_FM, FILTER_LOWPASS, FILTER_HIGHPASS = 0, 1, 2, 3
FILTER_NAMES = ["Additive", "Freq Mod", "Low Pass", "Hi Pass"]

WAVE_PRESETS = {
    "Sine": [255],
    "Saw": [int(255 / k) for k in range(1, 17)],
    "Square": [int(255 / k) if k % 2 else 0 for k in range(1, 16)],
    "Triangle": [int(255 / (k * k)) if k % 2 else 0 for k in range(1, 16)],
}

F16_MAX = 65504.0


class OmfError(ValueError):
    pass


@dataclass(eq=False)
class Note:
    start: int  # steps
    length: int  # steps
    semitone: int  # MIDI key
    velocity: int  # 0-255


@dataclass
class Filter:
    type: int = FILTER_ADDITIVE
    wave: int = 0
    data: int = 0


@dataclass
class Track:
    attack: float = 0.01
    decay: float = 0.1
    sustain: int = 200
    release: float = 0.15
    filters: list[Filter] = field(default_factory=lambda: [Filter()])
    notes: list[Note] = field(default_factory=list)


@dataclass
class Song:
    bpm: int = 120
    offset: int = 0  # cents
    waves: list[list[int]] = field(default_factory=lambda: [list(WAVE_PRESETS["Sine"])])
    tracks: list[Track] = field(default_factory=lambda: [Track()])

    def end_step(self) -> int:
        return max((n.start + n.length for t in self.tracks for n in t.notes), default=0)

    def step_seconds(self) -> float:
        return 60.0 / (max(1, self.bpm) * STEPS_PER_BEAT)

    # ---- serialisation -------------------------------------------------
    def to_bytes(self) -> bytes:
        if len(self.waves) > 255 or len(self.tracks) > 255:
            raise OmfError("OMF2 supports at most 255 waveforms and 255 tracks")
        out = bytearray(MAGIC)
        out += struct.pack(
            "<HhBB", _clamp(self.bpm, 0, 65535), _clamp(self.offset, -32768, 32767),
            len(self.waves), len(self.tracks),
        )
        for amps in self.waves:
            out += struct.pack("<H", len(amps))
            out += bytes(_clamp(a, 0, 255) for a in amps)
        for t in self.tracks:
            out += struct.pack(
                "<eeBe", _f16(t.attack), _f16(t.decay), _clamp(t.sustain, 0, 255), _f16(t.release)
            )
            out += struct.pack("<B", len(t.filters))
            for f in t.filters:
                out += struct.pack("<BBH", _clamp(f.type, 0, 255), _clamp(f.wave, 0, 255), _clamp(f.data, 0, 65535))
            notes = sorted(t.notes, key=lambda n: (n.start, n.semitone))
            out += struct.pack("<I", len(notes))
            for n in notes:
                out += struct.pack(
                    "<IHBB", _clamp(n.start, 0, 2**32 - 1), _clamp(n.length, 0, 65535),
                    _clamp(n.semitone, 0, 255), _clamp(n.velocity, 0, 255),
                )
        return bytes(out)

    @classmethod
    def from_bytes(cls, data: bytes) -> "Song":
        r = _Reader(data)
        if r.take(4) != MAGIC:
            raise OmfError("Not an OMF2 file (bad magic)")
        bpm, offset, n_waves, n_tracks = r.unpack("<HhBB")
        waves = []
        for _ in range(n_waves):
            (n,) = r.unpack("<H")
            waves.append(list(r.take(n)))
        tracks = []
        for _ in range(n_tracks):
            a, d, s, rel = r.unpack("<eeBe")
            (n_filters,) = r.unpack("<B")
            filters = [Filter(*r.unpack("<BBH")) for _ in range(n_filters)]
            (n_notes,) = r.unpack("<I")
            raw = r.take(n_notes * 8)
            notes = [Note(*struct.unpack_from("<IHBB", raw, i * 8)) for i in range(n_notes)]
            tracks.append(Track(_finite(a), _finite(d), s, _finite(rel), filters, notes))
        return cls(bpm, offset, waves, tracks)

    @classmethod
    def load(cls, path: str) -> "Song":
        with open(path, "rb") as fh:
            return cls.from_bytes(fh.read())

    def save(self, path: str) -> None:
        data = self.to_bytes()
        with open(path, "wb") as fh:
            fh.write(data)


class _Reader:
    def __init__(self, data: bytes):
        self.data, self.pos = data, 0

    def take(self, n: int) -> bytes:
        if self.pos + n > len(self.data):
            raise OmfError("Unexpected end of file")
        chunk = self.data[self.pos:self.pos + n]
        self.pos += n
        return chunk

    def unpack(self, fmt: str):
        return struct.unpack(fmt, self.take(struct.calcsize(fmt)))


def _clamp(v, lo, hi):
    return max(lo, min(hi, int(v)))


def _f16(v: float) -> float:
    if v != v:
        return 0.0
    return max(-F16_MAX, min(F16_MAX, float(v)))


def _finite(v: float) -> float:
    """NaN -> 0, inf -> largest half float (keeps the file loadable)."""
    if v != v:
        return 0.0
    return max(-F16_MAX, min(F16_MAX, v))
