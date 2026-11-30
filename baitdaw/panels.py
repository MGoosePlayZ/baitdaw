"""Side panels: tracks list, track inspector (envelope + filters), waveforms, song."""

from __future__ import annotations

import copy

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QPushButton, QScrollArea, QSlider, QSpinBox, QVBoxLayout,
                               QWidget)

from . import synth, theme
from .doc import Doc
from .omf import FILTER_ADDITIVE, FILTER_FM, FILTER_NAMES, WAVE_PRESETS, Filter, Track


def dim_label(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setProperty("dim", True)
    lab.setWordWrap(True)
    return lab


def button(text: str, tip: str = "", checkable: bool = False) -> QPushButton:
    b = QPushButton(text)
    b.setToolTip(tip)
    b.setCheckable(checkable)
    b.setFocusPolicy(Qt.NoFocus)
    return b


# ---------------------------------------------------------------- tracks
class TracksPanel(QWidget):
    activated = Signal(int)
    mutesChanged = Signal()

    def __init__(self, doc: Doc, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.muted: set[int] = set()
        self.solo: set[int] = set()
        self.list = QListWidget()
        self.list.setFocusPolicy(Qt.NoFocus)
        self.list.currentRowChanged.connect(self._row)
        add = button("+ Add", "Add a track (Ctrl+T)")
        dup = button("Copy", "Duplicate the selected track")
        rem = button("Remove", "Remove the selected track")
        self.mute = button("Mute", "Mute track (M)", True)
        self.solob = button("Solo", "Solo track (Shift+M)", True)
        add.clicked.connect(self.add_track)
        dup.clicked.connect(self.duplicate_track)
        rem.clicked.connect(self.remove_track)
        self.mute.clicked.connect(self.toggle_mute)
        self.solob.clicked.connect(self.toggle_solo)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.list, 1)
        r1, r2 = QHBoxLayout(), QHBoxLayout()
        for b in (add, dup, rem):
            r1.addWidget(b)
        for b in (self.mute, self.solob):
            r2.addWidget(b)
        lay.addLayout(r1)
        lay.addLayout(r2)
        self.rebuild(0)

    @property
    def current(self) -> int:
        return max(0, self.list.currentRow())

    def rebuild(self, select: int | None = None) -> None:
        select = self.current if select is None else select
        n = len(self.doc.song.tracks)
        self.muted = {i for i in self.muted if i < n}
        self.solo = {i for i in self.solo if i < n}
        self.list.blockSignals(True)
        self.list.clear()
        dim = theme.mix(theme.C("text"), theme.C("background"), 0.45)
        for i, t in enumerate(self.doc.song.tracks):
            tag = " (muted)" if i in self.muted else " (solo)" if i in self.solo else ""
            it = QListWidgetItem(f"Track {i + 1}   ·  {len(t.notes)} notes{tag}")
            if i in self.muted:
                it.setForeground(dim)
            self.list.addItem(it)
        self.list.setCurrentRow(max(0, min(select, n - 1)))
        self.list.blockSignals(False)
        self._sync_buttons()

    def _sync_buttons(self):
        self.mute.setChecked(self.current in self.muted)
        self.solob.setChecked(self.current in self.solo)

    def _row(self, row: int) -> None:
        if row >= 0:
            self._sync_buttons()
            self.activated.emit(row)

    def add_track(self):
        self.doc.edit()
        self.doc.song.tracks.append(Track())
        self.doc.touch(structural=True)
        self.list.setCurrentRow(len(self.doc.song.tracks) - 1)

    def duplicate_track(self):
        self.doc.edit()
        self.doc.song.tracks.insert(self.current + 1, copy.deepcopy(self.doc.song.tracks[self.current]))
        self.doc.touch(structural=True)
        self.list.setCurrentRow(self.current + 1)

    def remove_track(self):
        if len(self.doc.song.tracks) <= 1:
            return
        i = self.current
        self.doc.edit()
        del self.doc.song.tracks[i]
        shift = lambda s: {j - (j > i) for j in s if j != i}
        self.muted, self.solo = shift(self.muted), shift(self.solo)
        self.doc.touch(structural=True)
        self.list.setCurrentRow(max(0, i - 1))

    def toggle_mute(self):
        self.muted ^= {self.current}
        self.solo.discard(self.current)
        self._after_mix()

    def toggle_solo(self):
        self.solo ^= {self.current}
        self.muted.discard(self.current)
        self._after_mix()

    def _after_mix(self):
        self.rebuild(self.current)
        self.mutesChanged.emit()

    def audible(self) -> list[int]:
        n = len(self.doc.song.tracks)
        if self.solo:
            return [i for i in range(n) if i in self.solo]
        return [i for i in range(n) if i not in self.muted]


# ---------------------------------------------------------------- slider row
class ParamRow(QWidget):
    """Label + slider + value read-out. Maps integer slider units to a real value."""

    valueChanged = Signal(float)

    def __init__(self, label, lo, hi, scale=1.0, decimals=0, suffix="", parent=None):
        super().__init__(parent)
        self.scale, self.decimals, self.suffix = scale, decimals, suffix
        self.name = QLabel(label)
        self.name.setFixedWidth(62)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(lo, hi)
        self.slider.setFocusPolicy(Qt.NoFocus)
        self.read = QLabel()
        self.read.setFixedWidth(62)
        self.read.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        for w in (self.name, self.slider, self.read):
            lay.addWidget(w)
        self.slider.valueChanged.connect(self._changed)
        self._set_text()

    def _set_text(self):
        self.read.setText(f"{self.slider.value() * self.scale:.{self.decimals}f}{self.suffix}")

    def _changed(self, v):
        self._set_text()
        self.valueChanged.emit(v * self.scale)

    def set_value(self, real: float):
        self.slider.blockSignals(True)
        self.slider.setValue(int(round(real / self.scale)))
        self.slider.blockSignals(False)
        self._set_text()


# ---------------------------------------------------------------- track inspector
class TrackInspector(QWidget):
    def __init__(self, doc: Doc, parent=None):
        super().__init__(parent)
        self.doc, self.index, self._loading = doc, 0, False
        env = QGroupBox("Envelope (ADSR)")
        el = QVBoxLayout(env)
        self.a = ParamRow("Attack", 0, 3000, 0.001, 3, " s")
        self.d = ParamRow("Decay", 0, 3000, 0.001, 3, " s")
        self.s = ParamRow("Sustain", 0, 255, 1 / 255, 2)
        self.r = ParamRow("Release", 0, 5000, 0.001, 3, " s")
        for row, attr in ((self.a, "attack"), (self.d, "decay"), (self.r, "release")):
            row.valueChanged.connect(lambda v, at=attr: self._set(at, v))
            el.addWidget(row)
        self.s.valueChanged.connect(lambda v: self._set("sustain", int(round(v * 255))))
        el.insertWidget(2, self.s)
        fil = QGroupBox("Sound (filters, applied top to bottom)")
        fl = QVBoxLayout(fil)
        fl.addWidget(dim_label("Starts silent. Add waveforms with Additive, shape them with the others."))
        self.rows = QVBoxLayout()
        fl.addLayout(self.rows)
        add = button("+ Add filter")
        add.clicked.connect(self._add)
        fl.addWidget(add)
        lay = QVBoxLayout(self)
        lay.addWidget(env)
        lay.addWidget(fil)
        lay.addStretch(1)

    @property
    def track(self) -> Track:
        tr = self.doc.song.tracks
        return tr[min(self.index, len(tr) - 1)]

    def load(self, index: int | None = None) -> None:
        if index is not None:
            self.index = index
        t = self.track
        self.a.set_value(t.attack)
        self.d.set_value(t.decay)
        self.s.set_value(t.sustain / 255)
        self.r.set_value(t.release)
        self._rebuild_filters()

    def _set(self, attr, value):
        self.doc.edit(f"env:{attr}:{self.index}")
        setattr(self.track, attr, value)
        self.doc.touch()

    def _add(self):
        self.doc.edit()
        self.track.filters.append(Filter())
        self.doc.touch()
        self._rebuild_filters()

    def _rebuild_filters(self):
        while self.rows.count():
            w = self.rows.takeAt(0).widget()
            if w:
                w.setParent(None)
                w.deleteLater()
        for i, f in enumerate(self.track.filters):
            self.rows.addWidget(self._row(i, f))

    def _row(self, i: int, f: Filter) -> QWidget:
        box = QWidget()
        box.setStyleSheet(f"QWidget#frow {{ background: {theme.hexs(theme.C('secondary'))}; border-radius: 4px; }}")
        box.setObjectName("frow")
        v = QVBoxLayout(box)
        v.setContentsMargins(6, 6, 6, 6)
        top = QHBoxLayout()
        kind = QComboBox()
        kind.addItems(FILTER_NAMES)
        kind.setCurrentIndex(min(f.type, len(FILTER_NAMES) - 1))
        up, down, rm = button("▲", "Move up"), button("▼", "Move down"), button("✕", "Remove filter")
        for b in (up, down, rm):
            b.setFixedWidth(30)
        for w in (kind, up, down, rm):
            top.addWidget(w, 1 if w is kind else 0)
        bot = QHBoxLayout()
        wave = QSpinBox()
        wave.setPrefix("Wave ")
        wave.setRange(0, 255)
        wave.setValue(f.wave)
        data = QSpinBox()
        data.setRange(0, 65535)
        data.setValue(f.data)
        bot.addWidget(wave)
        bot.addWidget(data)
        hint = dim_label("")
        v.addLayout(top)
        v.addLayout(bot)
        v.addWidget(hint)

        def refresh():
            t = f.type
            wave.setEnabled(t in (FILTER_ADDITIVE, FILTER_FM))
            data.setEnabled(t != FILTER_ADDITIVE)
            data.setSuffix(" Hz" if t >= 2 else "")
            data.setPrefix("Index " if t == FILTER_FM else "")
            hint.setText(
                {0: "Adds the waveform to the sound.",
                 1: f"Waveform modulates the sound. Depth {f.data / 256:.2f}",
                 2: "Removes harmonics above the cutoff.",
                 3: "Removes harmonics below the cutoff."}.get(t, "Unknown filter (ignored)"))
            if f.wave >= len(self.doc.song.waves) and t in (0, 1):
                hint.setText(hint.text() + "  ⚠ no such waveform (silence)")

        def setf(attr, val):
            self.doc.edit(f"filter:{id(f)}:{attr}")
            setattr(f, attr, val)
            self.doc.touch()
            refresh()

        kind.currentIndexChanged.connect(lambda ix: setf("type", ix))
        wave.valueChanged.connect(lambda x: setf("wave", x))
        data.valueChanged.connect(lambda x: setf("data", x))
        up.clicked.connect(lambda: self._move(i, -1))
        down.clicked.connect(lambda: self._move(i, +1))
        rm.clicked.connect(lambda: self._remove(i))
        refresh()
        return box

    def _move(self, i, d):
        fs = self.track.filters
        if 0 <= i + d < len(fs):
            self.doc.edit()
            fs[i], fs[i + d] = fs[i + d], fs[i]
            self.doc.touch()
            self._rebuild_filters()

    def _remove(self, i):
        self.doc.edit()
        del self.track.filters[i]
        self.doc.touch()
        self._rebuild_filters()


# ---------------------------------------------------------------- waveform editor
class WaveEditor(QWidget):
    """Top: one cycle preview. Bottom: harmonic bars - click/drag to draw, right-drag clears,
    scroll over a bar to nudge it."""

    def __init__(self, doc: Doc, parent=None):
        super().__init__(parent)
        self.doc, self.wave = doc, 0
        self.setMinimumHeight(230)
        self.setMouseTracking(True)
        self._drag_idx = None

    @property
    def amps(self) -> list[int]:
        w = self.doc.song.waves
        return w[min(self.wave, len(w) - 1)] if w else []

    def _bars(self) -> QRectF:
        return QRectF(6, self.height() * 0.38, self.width() - 12, self.height() * 0.62 - 6)

    def _index(self, x) -> int:
        r = self._bars()
        n = max(1, len(self.amps))
        return int((x - r.left()) / (r.width() / n))

    def paintEvent(self, _):
        p = QPainter(self)
        bg, txt, pri, sec = (theme.C(k) for k in ("background", "text", "primary", "secondary"))
        p.fillRect(self.rect(), theme.mix(bg, QColor("#000000"), 0.25))
        amps = self.amps
        top = QRectF(6, 6, self.width() - 12, self.height() * 0.38 - 12)
        p.setPen(theme.mix(bg, txt, 0.15))
        p.drawLine(QPointF(top.left(), top.center().y()), QPointF(top.right(), top.center().y()))
        if amps:
            tab = synth.harmonic_table(amps)
            peak = max(1e-6, abs(tab).max())
            pts = [QPointF(top.left() + top.width() * i / len(tab), top.center().y() - tab[i] / peak * top.height() / 2)
                   for i in range(0, len(tab), 8)]
            p.setPen(QPen(theme.C("accent"), 1.5))
            p.drawPolyline(QPolygonF(pts))
        r = self._bars()
        n = max(1, len(amps))
        bw = r.width() / n
        for i, a in enumerate(amps):
            h = r.height() * a / 255
            p.fillRect(QRectF(r.left() + i * bw + 0.5, r.bottom() - h, max(1.0, bw - 1), h), pri)
        p.setPen(theme.on(bg) if bw >= 12 else Qt.NoPen)
        for i in range(n if bw >= 12 else 0):
            p.drawText(QRectF(r.left() + i * bw, r.bottom() - 14, bw, 14), Qt.AlignCenter, str(i + 1))

    def _paint_at(self, e, clear=False):
        r = self._bars()
        i = self._index(e.position().x())
        amps = self.amps
        if not (0 <= i < len(amps)):
            return
        val = 0 if clear else int(round(max(0.0, min(1.0, (r.bottom() - e.position().y()) / r.height())) * 255))
        lo, hi = (i, i) if self._drag_idx is None else sorted((self._drag_idx, i))
        for k in range(max(0, lo), min(len(amps) - 1, hi) + 1):
            amps[k] = val
        self._drag_idx = i
        self.doc.touch()

    def mousePressEvent(self, e):
        if e.position().y() < self._bars().top():
            return
        self.doc.edit()
        self._drag_idx = None
        self._paint_at(e, e.button() == Qt.RightButton)
        self._clear = e.button() == Qt.RightButton

    def mouseMoveEvent(self, e):
        if e.buttons() and self._drag_idx is not None:
            self._paint_at(e, self._clear)

    def mouseReleaseEvent(self, e):
        self._drag_idx = None

    def wheelEvent(self, e):
        i = self._index(e.position().x())
        amps = self.amps
        if 0 <= i < len(amps) and e.position().y() >= self._bars().top():
            self.doc.edit("harmwheel")
            amps[i] = max(0, min(255, amps[i] + int(e.angleDelta().y() / 120 * 8)))
            self.doc.touch()


class WavesPanel(QWidget):
    def __init__(self, doc: Doc, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.list = QListWidget()
        self.list.setFocusPolicy(Qt.NoFocus)
        self.list.setMaximumHeight(110)
        self.list.currentRowChanged.connect(self._row)
        add = button("+ Add")
        dup = button("Copy")
        rem = button("Remove")
        add.clicked.connect(self.add_wave)
        dup.clicked.connect(self.dup_wave)
        rem.clicked.connect(self.remove_wave)
        self.editor = WaveEditor(doc)
        self.count = QSpinBox()
        self.count.setRange(1, 256)
        self.count.setPrefix("Harmonics: ")
        self.count.valueChanged.connect(self._count)
        self.preset = QComboBox()
        self.preset.addItem("Preset…")
        self.preset.addItems(list(WAVE_PRESETS))
        self.preset.activated.connect(self._preset)
        lay = QVBoxLayout(self)
        lay.addWidget(self.list)
        row = QHBoxLayout()
        for b in (add, dup, rem):
            row.addWidget(b)
        lay.addLayout(row)
        lay.addWidget(self.editor, 1)
        row2 = QHBoxLayout()
        row2.addWidget(self.count)
        row2.addWidget(self.preset)
        lay.addLayout(row2)
        lay.addWidget(dim_label("Click or drag the bars to draw harmonics. Right-drag clears. Scroll over a bar to nudge."))
        doc.changed.connect(self.editor.update)
        self.rebuild(0)

    @property
    def current(self) -> int:
        return max(0, self.list.currentRow())

    def rebuild(self, select: int | None = None):
        select = self.current if select is None else select
        waves = self.doc.song.waves
        self.list.blockSignals(True)
        self.list.clear()
        for i, w in enumerate(waves):
            self.list.addItem(f"Wave {i}  ·  {len(w)} harmonics")
        self.list.setCurrentRow(max(0, min(select, len(waves) - 1)))
        self.list.blockSignals(False)
        self._row(self.current)

    def _row(self, row):
        self.editor.wave = max(0, row)
        self.count.blockSignals(True)
        self.count.setValue(len(self.editor.amps) or 1)
        self.count.blockSignals(False)
        self.editor.update()

    def add_wave(self):
        if len(self.doc.song.waves) >= 255:
            return
        self.doc.edit()
        self.doc.song.waves.append(list(WAVE_PRESETS["Sine"]))
        self.doc.touch(structural=True)
        self.list.setCurrentRow(len(self.doc.song.waves) - 1)

    def dup_wave(self):
        if len(self.doc.song.waves) >= 255:
            return
        self.doc.edit()
        self.doc.song.waves.append(list(self.editor.amps))
        self.doc.touch(structural=True)
        self.list.setCurrentRow(len(self.doc.song.waves) - 1)

    def remove_wave(self):
        waves, i = self.doc.song.waves, self.current
        if len(waves) <= 1:
            return
        self.doc.edit()
        del waves[i]
        for t in self.doc.song.tracks:  # keep filters valid: later waves shift down, removed one -> wave 0
            for f in t.filters:
                f.wave = 0 if f.wave == i else f.wave - (f.wave > i)
        self.doc.touch(structural=True)
        self.list.setCurrentRow(max(0, i - 1))

    def _count(self, n):
        amps = self.editor.amps
        self.doc.edit("harmcount")
        if n < len(amps):
            del amps[n:]
        else:
            amps.extend([0] * (n - len(amps)))
        self.doc.touch()
        self.rebuild(self.current)

    def _preset(self, ix):
        if ix <= 0:
            return
        self.doc.edit()
        self.doc.song.waves[self.current] = list(WAVE_PRESETS[self.preset.itemText(ix)])
        self.preset.setCurrentIndex(0)
        self.doc.touch()
        self.rebuild(self.current)


# ---------------------------------------------------------------- song
class SongPanel(QWidget):
    def __init__(self, doc: Doc, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.offset = QSpinBox()
        self.offset.setRange(-1200, 1200)
        self.offset.setSuffix(" cents")
        self.offset.valueChanged.connect(self._offset)
        self.info = dim_label("")
        form = QFormLayout()
        form.addRow("Tuning offset", self.offset)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(dim_label("Shifts every note. 100 cents = 1 semitone."))
        lay.addSpacing(10)
        lay.addWidget(self.info)
        lay.addStretch(1)
        doc.changed.connect(self.refresh)
        self.refresh()

    def _offset(self, v):
        self.doc.edit("offset")
        self.doc.song.offset = v
        self.doc.touch()

    def refresh(self):
        s = self.doc.song
        self.offset.blockSignals(True)
        self.offset.setValue(max(-1200, min(1200, s.offset)))
        self.offset.blockSignals(False)
        notes = sum(len(t.notes) for t in s.tracks)
        self.info.setText(f"{len(s.tracks)} tracks · {len(s.waves)} waveforms · {notes} notes\n"
                          f"File size: {len(s.to_bytes())} bytes")


def scrolling(widget: QWidget) -> QScrollArea:
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setFrameShape(QScrollArea.NoFrame)
    sa.setWidget(widget)
    return sa
