"""Document model with undo/redo (snapshot based - OMF songs are tiny)."""

from __future__ import annotations

import copy
import time

from PySide6.QtCore import QObject, Signal

from .omf import Song

MAX_UNDO = 100
GROUP_SECONDS = 0.8


class Doc(QObject):
    changed = Signal()  # anything changed (repaint, mark dirty, invalidate audio)
    structure = Signal()  # tracks/waves added, removed or replaced (rebuild panels)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.song = Song()
        self.path: str | None = None
        self.dirty = False
        self._undo: list[Song] = []
        self._redo: list[Song] = []
        self._key: str | None = None
        self._key_time = 0.0

    def replace(self, song: Song, path: str | None) -> None:
        self.song, self.path, self.dirty = song, path, False
        self._undo.clear()
        self._redo.clear()
        self._key = None
        self.structure.emit()
        self.changed.emit()

    def edit(self, key: str | None = None) -> None:
        """Call right BEFORE mutating. Repeated edits with the same key inside a short
        window (slider drags, wheel bursts) share one undo step."""
        now = time.monotonic()
        if key is not None and key == self._key and now - self._key_time < GROUP_SECONDS:
            self._key_time = now
            return
        self._key, self._key_time = key, now
        self._undo.append(copy.deepcopy(self.song))
        del self._undo[:-MAX_UNDO]
        self._redo.clear()

    def touch(self, structural: bool = False) -> None:
        self.dirty = True
        if structural:
            self.structure.emit()
        self.changed.emit()

    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> None:
        if self._undo:
            self._redo.append(copy.deepcopy(self.song))
            self.song = self._undo.pop()
            self._key = None
            self.touch(structural=True)

    def redo(self) -> None:
        if self._redo:
            self._undo.append(copy.deepcopy(self.song))
            self.song = self._redo.pop()
            self._key = None
            self.touch(structural=True)
