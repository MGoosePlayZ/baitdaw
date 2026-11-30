"""Playback through QtMultimedia (QAudioSink fed from an in-memory PCM buffer)."""

from __future__ import annotations

import os

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QObject
from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices

from .synth import SR

BYTES_PER_FRAME = 4  # stereo int16


class Player(QObject):
    """Audio output is created lazily on first use. Set BAITDAW_NO_AUDIO=1 to disable."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.sink: QAudioSink | None = None
        self._ba = QByteArray()
        self._buf: QBuffer | None = None
        self._t0 = 0.0
        self.playing = False
        self.error = ""
        self._ready = False

    def _init(self) -> None:
        if self._ready:
            return
        self._ready = True
        if os.environ.get("BAITDAW_NO_AUDIO"):
            self.error = "Audio disabled (BAITDAW_NO_AUDIO)"
            return
        dev = QMediaDevices.defaultAudioOutput()
        fmt = QAudioFormat()
        fmt.setSampleRate(SR)
        fmt.setChannelCount(2)
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        if dev.isNull():
            self.error = "No audio output device found"
        elif not dev.isFormatSupported(fmt):
            self.error = "Audio device does not support 44.1 kHz stereo 16-bit"
        else:
            self.sink = QAudioSink(dev, fmt, self)

    @property
    def available(self) -> bool:
        self._init()
        return self.sink is not None

    def play(self, pcm: bytes, start_seconds: float = 0.0) -> None:
        self.stop()
        self._init()
        if self.sink is None:
            return
        first = int(max(0.0, start_seconds) * SR) * BYTES_PER_FRAME
        if first >= len(pcm):
            return
        self._ba = QByteArray(pcm)  # keep alive while the sink reads
        self._buf = QBuffer(self._ba, self)
        self._buf.open(QIODevice.ReadOnly)
        self._buf.seek(first)
        self._t0 = start_seconds
        self.sink.start(self._buf)
        self.playing = True

    def stop(self) -> None:
        if self.sink is not None:
            self.sink.stop()
        if self._buf is not None:
            self._buf.close()
            self._buf = None
        self.playing = False

    def position(self) -> float:
        """Seconds of song time currently being heard."""
        if self.sink is None or not self.playing:
            return self._t0
        return self._t0 + self.sink.processedUSecs() / 1e6
