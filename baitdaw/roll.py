"""Piano roll: draw / select / move / resize / scroll-to-edit notes with the mouse."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QGridLayout, QScrollBar, QSizePolicy, QWidget

from . import theme
from .doc import Doc
from .omf import Note

KEY_W = 58
RULER_H = 24
NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
BLACK = {1, 3, 6, 8, 10}
MAX_PITCH = 127
VEL_STEP = 8  # velocity change per wheel notch
SNAPS = [("1 step (1/16)", 1), ("2 steps (1/8)", 2), ("Beat (4)", 4), ("2 beats (8)", 8), ("Bar (16)", 16)]


def note_name(p: int) -> str:
    return f"{NOTE_NAMES[p % 12]}{p // 12 - 1}"


class Roll(QWidget):
    seekRequested = Signal(float)  # steps
    previewRequested = Signal(int, int)  # pitch, velocity
    viewChanged = Signal()
    selectionChanged = Signal()
    info = Signal(str)

    def __init__(self, doc: Doc, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.track = 0
        self.tool = "draw"  # "draw" | "select"
        self.snap = 1
        self.last_len = 4  # length / velocity copied to the next placed note
        self.last_vel = 200
        self.follow = True
        self.sel: set[Note] = set()
        self.playhead = 0.0
        self.playing = False
        self.sx, self.sy = 22.0, 16.0  # pixels per step / per semitone
        self.x0 = 0.0  # first visible step
        self.top = 84.0  # pitch coordinate at the top edge of the grid
        self._mode = None
        self._edit_open = False
        self._wacc = 0.0
        self._wheel_key = None
        self._hover: Note | None = None
        self._key_down: int | None = None
        self._clip: list[tuple[int, int, int, int]] = []
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(360, 220)
        self.setFont(QFont(self.font().family(), 8))

    # ---- helpers ------------------------------------------------------------
    @property
    def notes(self) -> list[Note]:
        t = self.doc.song.tracks
        return t[self.track].notes if 0 <= self.track < len(t) else []

    def step_at(self, x: float) -> float:
        return self.x0 + (x - KEY_W) / self.sx

    def x_of(self, step: float) -> float:
        return KEY_W + (step - self.x0) * self.sx

    def pitch_at(self, y: float) -> int:
        return int(math.floor(self.top - (y - RULER_H) / self.sy))

    def y_of(self, pitch: float) -> float:
        return RULER_H + (self.top - (pitch + 1)) * self.sy

    def vis_steps(self) -> float:
        return max(1.0, (self.width() - KEY_W) / self.sx)

    def vis_rows(self) -> float:
        return max(1.0, (self.height() - RULER_H) / self.sy)

    def total_steps(self) -> int:
        end = max(self.doc.song.end_step(), int(self.playhead))
        return max(128, ((end + 64) // 16 + 1) * 16)

    def note_rect(self, n: Note) -> QRectF:
        return QRectF(self.x_of(n.start), self.y_of(n.semitone), max(2.0, n.length * self.sx), self.sy)

    def note_at(self, pos: QPointF) -> Note | None:
        for n in reversed(self.notes):
            if self.note_rect(n).contains(pos):
                return n
        return None

    def snap_floor(self, step: float) -> int:
        return max(0, int(math.floor(step / self.snap)) * self.snap)

    def snap_round(self, step: float) -> int:
        return int(round(step / self.snap)) * self.snap

    def clamp_view(self) -> None:
        self.x0 = max(0.0, min(self.x0, max(0.0, self.total_steps() - self.vis_steps())))
        self.top = max(min(self.vis_rows(), MAX_PITCH + 1), min(self.top, MAX_PITCH + 1))

    def set_view(self, x0: float | None = None, top: float | None = None) -> None:
        if x0 is not None:
            self.x0 = x0
        if top is not None:
            self.top = top
        self.clamp_view()
        self.viewChanged.emit()
        self.update()

    def fit_view(self) -> None:
        notes = [n for t in self.doc.song.tracks for n in t.notes]
        self.x0 = 0.0
        if notes:
            mid = sorted(n.semitone for n in notes)[len(notes) // 2]
            self.top = mid + self.vis_rows() / 2
        else:
            self.top = 60 + self.vis_rows() / 2
        self.clamp_view()
        self.viewChanged.emit()
        self.update()

    def set_playhead(self, step: float) -> None:
        self.playhead = max(0.0, step)
        if self.follow and self.playing:
            if self.playhead > self.x0 + self.vis_steps() - 2 or self.playhead < self.x0:
                self.x0 = max(0.0, self.playhead - 2)
                self.clamp_view()
                self.viewChanged.emit()
        self.update()

    def set_selection(self, notes) -> None:
        self.sel = set(notes)
        self.selectionChanged.emit()
        self.update()

    def resizeEvent(self, e):
        self.clamp_view()
        self.viewChanged.emit()

    # ---- painting -----------------------------------------------------------
    def paintEvent(self, _):
        p = QPainter(self)
        bg, txt, pri, acc, sec = (theme.C(k) for k in ("background", "text", "primary", "accent", "secondary"))
        w, h = self.width(), self.height()
        grid = QRectF(KEY_W, RULER_H, w - KEY_W, h - RULER_H)
        p.fillRect(self.rect(), bg)

        p0 = max(0, self.pitch_at(h))
        p1 = min(MAX_PITCH, self.pitch_at(RULER_H))
        row_dark = theme.mix(bg, QColor("#000000"), 0.16)
        line = theme.mix(bg, txt, 0.07)
        beat = theme.mix(bg, txt, 0.13)
        bar = theme.mix(bg, txt, 0.26)
        oct_line = theme.mix(bg, txt, 0.18)

        p.save()
        p.setClipRect(grid)
        for pitch in range(p0, p1 + 1):
            y = self.y_of(pitch)
            if pitch % 12 in BLACK:
                p.fillRect(QRectF(KEY_W, y, w, self.sy), row_dark)
            p.setPen(oct_line if pitch % 12 == 0 else line)
            p.drawLine(QPointF(KEY_W, y + self.sy), QPointF(w, y + self.sy))
        s0, s1 = int(self.x0), int(self.x0 + self.vis_steps()) + 1
        for s in range(s0, s1 + 1):
            if s % 16 == 0:
                p.setPen(bar)
            elif s % 4 == 0:
                p.setPen(beat)
            elif self.sx >= 9:
                p.setPen(line)
            else:
                continue
            x = self.x_of(s)
            p.drawLine(QPointF(x, RULER_H), QPointF(x, h))

        # other tracks, ghosted
        ghost = theme.mix(bg, txt, 0.17)
        for ti, t in enumerate(self.doc.song.tracks):
            if ti == self.track:
                continue
            for n in t.notes:
                r = self.note_rect(n)
                if r.right() < KEY_W or r.left() > w or r.bottom() < RULER_H or r.top() > h:
                    continue
                p.fillRect(r.adjusted(0, 1, -1, -1), ghost)

        # active track
        small = QFont(self.font())
        p.setFont(small)
        for n in self.notes:
            r = self.note_rect(n)
            if r.right() < KEY_W or r.left() > w or r.bottom() < RULER_H or r.top() > h:
                continue
            t = n.velocity / 255.0
            base = acc if n in self.sel else pri
            fill = theme.mix(bg, base, 0.30 + 0.70 * t)
            rr = r.adjusted(0, 1, -1, -1)
            p.fillRect(rr, fill)
            p.setPen(QPen(theme.mix(fill, txt, 0.45 if n in self.sel else 0.25)))
            p.drawRect(rr.adjusted(0, 0, -1, -1))
            if rr.width() > 30 and self.sy >= 13:
                p.setPen(theme.on(fill))
                p.drawText(rr.adjusted(4, 0, -2, 0), Qt.AlignVCenter | Qt.AlignLeft, note_name(n.semitone))
        if self._mode == "band":
            r = self._band_rect()
            c = QColor(acc)
            c.setAlpha(45)
            p.fillRect(r, c)
            p.setPen(QPen(acc))
            p.drawRect(r)
        p.restore()

        # playhead
        px = self.x_of(self.playhead)
        if KEY_W <= px <= w:
            p.setPen(QPen(acc, 1.5))
            p.drawLine(QPointF(px, 0), QPointF(px, h))
            p.setBrush(acc)
            p.setPen(Qt.NoPen)
            p.drawPolygon(QPolygonF([QPointF(px - 6, 0), QPointF(px + 6, 0), QPointF(px, 9)]))

        # ruler
        p.fillRect(QRectF(KEY_W, 0, w, RULER_H - 1), sec)
        p.setPen(theme.on(sec))
        for s in range(s0, s1 + 1):
            x = self.x_of(s)
            if s % 16 == 0:
                p.drawText(QRectF(x + 4, 0, 40, RULER_H - 6), Qt.AlignVCenter | Qt.AlignLeft, str(s // 16 + 1))
                p.drawLine(QPointF(x, RULER_H - 9), QPointF(x, RULER_H - 1))
            elif s % 4 == 0:
                p.drawLine(QPointF(x, RULER_H - 5), QPointF(x, RULER_H - 1))
        if KEY_W <= px <= w:
            p.setBrush(acc)
            p.setPen(Qt.NoPen)
            p.drawPolygon(QPolygonF([QPointF(px - 6, 0), QPointF(px + 6, 0), QPointF(px, 9)]))

        # keyboard
        white = theme.mix(txt, bg, 0.14)
        black = theme.mix(bg, QColor("#000000"), 0.45)
        p.setClipRect(QRectF(0, RULER_H, KEY_W, h))
        p.setFont(small)
        for pitch in range(p0, p1 + 1):
            y = self.y_of(pitch)
            is_black = pitch % 12 in BLACK
            fill = acc if pitch == self._key_down else (black if is_black else white)
            p.fillRect(QRectF(0, y, KEY_W - 1, self.sy), fill)
            p.setPen(theme.mix(fill, bg, 0.5))
            p.drawLine(QPointF(0, y + self.sy), QPointF(KEY_W - 1, y + self.sy))
            if pitch % 12 == 0 or pitch == self._key_down:
                p.setPen(theme.on(fill))
                p.drawText(QRectF(4, y, KEY_W - 8, self.sy), Qt.AlignVCenter | Qt.AlignRight, note_name(pitch))
        p.setClipping(False)
        p.fillRect(QRectF(0, 0, KEY_W, RULER_H), sec)
        p.setPen(theme.on(sec))
        p.drawText(QRectF(0, 0, KEY_W, RULER_H), Qt.AlignCenter, f"Trk {self.track + 1}")

    def _band_rect(self) -> QRectF:
        a, b = self._band
        return QRectF(a, b).normalized()

    # ---- editing primitives -------------------------------------------------
    def _begin_edit(self) -> None:
        if not self._edit_open:
            self.doc.edit()
            self._edit_open = True

    def _info_for(self, n: Note | None) -> None:
        if n is None:
            self.info.emit("")
        else:
            self.info.emit(f"{note_name(n.semitone)}   start {n.start}   length {n.length}   velocity {n.velocity}")

    def _set_velocity(self, notes, delta: float) -> None:
        self._begin_edit()
        for n in notes:
            n.velocity = int(max(0, min(255, round(n.velocity + delta))))
        self.doc.touch()

    # public actions (also bound to shortcuts) ------------------------------
    def move_selection(self, dstep: int, dpitch: int) -> None:
        if not self.sel:
            return
        dstep = max(dstep, -min(n.start for n in self.sel))
        dpitch = max(-min(n.semitone for n in self.sel), min(MAX_PITCH - max(n.semitone for n in self.sel), dpitch))
        if dstep == 0 and dpitch == 0:
            return
        self.doc.edit("nudge")
        for n in self.sel:
            n.start += dstep
            n.semitone += dpitch
        self.doc.touch()
        if dpitch:
            self.previewRequested.emit(max(n.semitone for n in self.sel), self.last_vel)

    def delete_selected(self) -> None:
        if not self.sel:
            return
        self.doc.edit()
        self.notes[:] = [n for n in self.notes if n not in self.sel]
        self.sel.clear()
        self.selectionChanged.emit()
        self.doc.touch()

    def select_all(self) -> None:
        self.set_selection(self.notes)

    def quantize(self) -> None:
        if not self.sel:
            return
        self.doc.edit()
        for n in self.sel:
            n.start = max(0, self.snap_round(n.start))
        self.doc.touch()

    def transpose(self, semitones: int) -> None:
        self.move_selection(0, semitones)

    def copy(self) -> None:
        if self.sel:
            t0 = min(n.start for n in self.sel)
            self._clip = [(n.start - t0, n.length, n.semitone, n.velocity) for n in sorted(self.sel, key=lambda n: n.start)]

    def cut(self) -> None:
        self.copy()
        self.delete_selected()

    def paste(self, at_step: float | None = None) -> None:
        if not self._clip:
            return
        at = int(self.playhead if at_step is None else at_step)
        self.doc.edit()
        new = [Note(at + s, ln, sm, v) for s, ln, sm, v in self._clip]
        self.notes.extend(new)
        self.set_selection(new)
        self.doc.touch()

    def duplicate(self) -> None:
        if not self.sel:
            return
        span = max(n.start + n.length for n in self.sel) - min(n.start for n in self.sel)
        self.doc.edit()
        new = [Note(n.start + span, n.length, n.semitone, n.velocity) for n in self.sel]
        self.notes.extend(new)
        self.set_selection(new)
        self.doc.touch()

    def zoom(self, fx: float = 1.0, fy: float = 1.0, anchor: QPointF | None = None) -> None:
        a = anchor or QPointF(KEY_W + (self.width() - KEY_W) / 2, RULER_H + (self.height() - RULER_H) / 2)
        step, pitch = self.step_at(a.x()), self.top - (a.y() - RULER_H) / self.sy
        self.sx = max(3.0, min(120.0, self.sx * fx))
        self.sy = max(8.0, min(40.0, self.sy * fy))
        self.x0 = step - (a.x() - KEY_W) / self.sx
        self.top = pitch + (a.y() - RULER_H) / self.sy
        self.clamp_view()
        self.viewChanged.emit()
        self.update()

    # ---- mouse --------------------------------------------------------------
    def mousePressEvent(self, e):
        self.setFocus()
        pos = e.position()
        x, y = pos.x(), pos.y()
        self._edit_open = False
        if e.button() == Qt.MiddleButton:
            self._mode = "pan"
            self._pan = (pos, self.x0, self.top)
            self.setCursor(Qt.ClosedHandCursor)
            return
        if y < RULER_H and x >= KEY_W:
            self._mode = "seek"
            self.seekRequested.emit(max(0.0, math.floor(self.step_at(x))))
            return
        if x < KEY_W:
            if y >= RULER_H and e.button() == Qt.LeftButton:
                self._mode = "key"
                self._key_down = max(0, min(MAX_PITCH, self.pitch_at(y)))
                self.previewRequested.emit(self._key_down, self.last_vel)
                self.update()
            return
        if e.button() == Qt.RightButton:
            self._mode = "erase"
            self._erase_at(pos)
            return
        if e.button() != Qt.LeftButton:
            return
        hit = self.note_at(pos)
        shift = bool(e.modifiers() & Qt.ShiftModifier)
        if hit is not None:
            if shift and self.tool == "select":
                self.set_selection(self.sel ^ {hit})
                if hit not in self.sel:
                    self._mode = None
                    return
            elif hit not in self.sel:
                self.set_selection(self.sel | {hit} if shift else {hit})
            rr = self.note_rect(hit)
            edge = min(7.0, rr.width() / 3)
            self._mode = "resize" if x > rr.right() - edge else "move"
            self._grab = hit
            self._ps, self._pp = self.step_at(x), self.pitch_at(y)
            self._orig = {n: (n.start, n.length, n.semitone) for n in self.sel}
            self._last_delta = (0, 0)
            if self._mode == "move":
                self.previewRequested.emit(hit.semitone, hit.velocity)
            return
        if self.tool == "select":
            self._mode = "band"
            self._band = (pos, pos)
            self._base = set(self.sel) if shift else set()
            self.set_selection(self._base)
            return
        # draw tool on empty space: place a note that inherits length + velocity
        pitch = max(0, min(MAX_PITCH, self.pitch_at(y)))
        self._begin_edit()
        n = Note(self.snap_floor(self.step_at(x)), self.last_len, pitch, self.last_vel)
        self.notes.append(n)
        self.set_selection({n})
        self._mode, self._new, self._px = "new", n, x
        self.doc.touch()
        self.previewRequested.emit(pitch, n.velocity)
        self._info_for(n)

    def mouseMoveEvent(self, e):
        pos = e.position()
        x, y = pos.x(), pos.y()
        m = self._mode
        if m is None:
            hit = self.note_at(pos) if x >= KEY_W and y >= RULER_H else None
            if hit is not self._hover:
                self._hover = hit
                self._info_for(hit)
            if hit is not None:
                near = x > self.note_rect(hit).right() - min(7.0, self.note_rect(hit).width() / 3)
                self.setCursor(Qt.SizeHorCursor if near else Qt.SizeAllCursor)
            else:
                self.setCursor(Qt.PointingHandCursor if y < RULER_H else (Qt.ArrowCursor if x < KEY_W else Qt.CrossCursor))
            return
        if m == "pan":
            p0, x0, top = self._pan
            self.set_view(x0 - (x - p0.x()) / self.sx, top + (y - p0.y()) / self.sy)
        elif m == "seek":
            self.seekRequested.emit(max(0.0, math.floor(self.step_at(x))))
        elif m == "erase":
            self._erase_at(pos)
        elif m == "key":
            k = max(0, min(MAX_PITCH, self.pitch_at(y)))
            if k != self._key_down and x < KEY_W + 200:
                self._key_down = k
                self.previewRequested.emit(k, self.last_vel)
                self.update()
        elif m == "new":
            if abs(x - self._px) > 5:
                end = self.snap_round(self.step_at(x))
                ln = max(1, end - self._new.start)
                if ln != self._new.length:
                    self._new.length = self.last_len = ln
                    self.doc.touch()
            self._info_for(self._new)
        elif m == "move":
            ds = int(round((self.step_at(x) - self._ps) / self.snap)) * self.snap
            dp = self.pitch_at(y) - self._pp
            ds = max(ds, -min(o[0] for o in self._orig.values()))
            lo = -min(o[2] for o in self._orig.values())
            hi = MAX_PITCH - max(o[2] for o in self._orig.values())
            dp = max(lo, min(hi, dp))
            if (ds, dp) != self._last_delta:
                self._begin_edit()
                for n, o in self._orig.items():
                    n.start, n.semitone = o[0] + ds, o[2] + dp
                if dp != self._last_delta[1]:
                    self.previewRequested.emit(self._grab.semitone, self._grab.velocity)
                self._last_delta = (ds, dp)
                self.doc.touch()
            self._info_for(self._grab)
        elif m == "resize":
            g = self._orig[self._grab]
            dl = self.snap_round(self.step_at(x)) - (g[0] + g[1])
            if dl != self._last_delta[0]:
                self._begin_edit()
                for n, o in self._orig.items():
                    n.length = max(1, min(65535, o[1] + dl))
                self._last_delta = (dl, 0)
                self.last_len = self._grab.length
                self.doc.touch()
            self._info_for(self._grab)
        elif m == "band":
            self._band = (self._band[0], pos)
            r = self._band_rect()
            self.set_selection(self._base | {n for n in self.notes if self.note_rect(n).intersects(r)})

    def mouseReleaseEvent(self, e):
        if self._mode == "key":
            self._key_down = None
        if self._mode == "pan":
            self.unsetCursor()
        self._mode = None
        self._edit_open = False
        self.update()

    def _erase_at(self, pos: QPointF) -> None:
        hit = self.note_at(pos)
        if hit is not None:
            self._begin_edit()
            self.notes.remove(hit)
            self.sel.discard(hit)
            self._hover = None
            self.selectionChanged.emit()
            self.doc.touch()

    def leaveEvent(self, _):
        self._hover = None
        self.info.emit("")

    def wheelEvent(self, e):
        d = e.angleDelta().y() or e.angleDelta().x()
        if d == 0:
            return
        pos, mods = e.position(), e.modifiers()
        if mods & Qt.ControlModifier:
            f = 1.12 ** (d / 120)
            if mods & Qt.ShiftModifier:
                self.zoom(1.0, f, pos)
            else:
                self.zoom(f, 1.0, pos)
            return
        in_grid = pos.x() >= KEY_W and pos.y() >= RULER_H
        hit = self.note_at(pos) if in_grid else None
        self._wacc += d
        notches = math.trunc(self._wacc / 120)
        if in_grid and self.tool == "select" and self.sel and not (mods & Qt.AltModifier):
            # selection tool: scroll moves the selection up/down by semitones
            if notches:
                self._wacc -= notches * 120
                self.move_selection(0, notches)
        elif in_grid and (hit is not None or (self.sel and mods & Qt.AltModifier)):
            targets = self.sel if (hit is None or hit in self.sel) else {hit}
            fine = bool(mods & Qt.ShiftModifier)
            amount = d / 120 * (1 if fine else VEL_STEP)
            self.doc.edit("velocity")
            self._edit_open = True  # already checkpointed
            self._set_velocity(targets, amount)
            self._wacc = 0.0
            self._edit_open = False
            ref = hit or next(iter(targets))
            self.last_vel = ref.velocity
            self._info_for(ref)
        else:
            self._wacc = 0.0
            if mods & Qt.ShiftModifier or e.angleDelta().x():
                self.set_view(x0=self.x0 - d / 120 * 4)
            else:
                self.set_view(top=self.top + d / 120 * 3)


class RollView(QWidget):
    """Roll + scroll bars."""

    def __init__(self, doc: Doc, parent=None):
        super().__init__(parent)
        self.roll = Roll(doc, self)
        self.h = QScrollBar(Qt.Horizontal)
        self.v = QScrollBar(Qt.Vertical)
        g = QGridLayout(self)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(0)
        g.addWidget(self.roll, 0, 0)
        g.addWidget(self.v, 0, 1)
        g.addWidget(self.h, 1, 0)
        self.roll.viewChanged.connect(self.sync)
        self.h.valueChanged.connect(lambda v: self._scrolled())
        self.v.valueChanged.connect(lambda v: self._scrolled())
        doc.changed.connect(self.sync)

    def _scrolled(self):
        if self._syncing:
            return
        self.roll.set_view(x0=float(self.h.value()), top=128.0 - self.v.value())

    _syncing = False

    def sync(self):
        r = self.roll
        self._syncing = True
        self.h.setRange(0, max(0, int(r.total_steps() - r.vis_steps())))
        self.h.setPageStep(int(r.vis_steps()))
        self.h.setValue(int(r.x0))
        self.v.setRange(0, max(0, int(128 - r.vis_rows())))
        self.v.setPageStep(int(r.vis_rows()))
        self.v.setValue(int(128 - r.top))
        self._syncing = False
