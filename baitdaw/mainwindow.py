"""Main window: toolbar, tracks, piano roll, inspector tabs, shortcuts, playback, file I/O."""

from __future__ import annotations

import wave

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFileDialog, QLabel, QMainWindow, QMessageBox,
                               QPushButton, QSpinBox, QSplitter, QTabWidget, QToolBar, QVBoxLayout, QWidget)

from . import __version__, synth, theme
from .audio import Player
from .doc import Doc
from .omf import OmfError, Song, Track
from .panels import SongPanel, TrackInspector, TracksPanel, WavesPanel, scrolling
from .roll import SNAPS, RollView

KEYBINDS = [
    ("Playback", [
        ("Space", "Play / pause"), ("Enter", "Stop (back to start point)"), ("Home", "Go to start"),
        ("L", "Loop on/off"), ("F", "Follow playhead on/off"), ("Click ruler", "Set start point"),
    ]),
    ("Tools", [
        ("D", "Draw tool"), ("S", "Select tool"), ("[  ]", "Finer / coarser grid"),
    ]),
    ("Draw tool", [
        ("Click empty", "Place note (copies last length + velocity)"), ("Drag after click", "Set note length"),
        ("Drag note", "Move"), ("Drag note's right edge", "Resize"), ("Right-click / drag", "Delete notes"),
        ("Scroll on note", "Change velocity (Shift = fine)"),
    ]),
    ("Select tool", [
        ("Drag empty", "Box select (Shift = add)"), ("Click note", "Select (Shift = toggle)"),
        ("Scroll", "Move selection up / down semitones"), ("Alt + scroll", "Change selection velocity"),
        ("Drag selection", "Move"),
    ]),
    ("Editing", [
        ("Ctrl+Z / Ctrl+Y", "Undo / redo"), ("Ctrl+A", "Select all"), ("Esc", "Deselect"),
        ("Ctrl+C / X / V", "Copy / cut / paste at start point"), ("Ctrl+D", "Duplicate after selection"),
        ("Delete", "Delete selection"), ("Arrows", "Nudge 1 step / 1 semitone"),
        ("Ctrl+Left/Right", "Nudge 1 beat"), ("Shift+Up/Down", "Octave up / down"), ("Q", "Quantize to grid"),
    ]),
    ("Tracks", [
        ("Page Up / Down", "Previous / next track"), ("Ctrl+T", "Add track"), ("M", "Mute track"),
        ("Shift+M", "Solo track"),
    ]),
    ("View", [
        ("Ctrl+Scroll", "Zoom time (Shift = zoom pitch)"), ("Scroll", "Scroll pitch (Shift = time)"),
        ("Middle-drag", "Pan"), ("Ctrl + / Ctrl -", "Zoom in / out"),
    ]),
    ("File", [
        ("Ctrl+N / O / S", "New / open / save"), ("Ctrl+Shift+S", "Save as"), ("Ctrl+E", "Export WAV"),
        ("F1", "This list"),
    ]),
]

HINTS = {
    "draw": "DRAW  ·  click = place note (copies last length & velocity)  ·  drag = move/resize  ·  right-click = delete  ·  scroll on note = velocity  ·  F1 = all keys",
    "select": "SELECT  ·  drag = box select  ·  scroll = move selection by semitones  ·  Alt+scroll = velocity  ·  arrows = nudge  ·  F1 = all keys",
}


class KeysDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Keybinds & mouse")
        lay = QVBoxLayout(self)
        html = ["<table cellpadding='3'>"]
        for title, rows in KEYBINDS:
            html.append(f"<tr><td colspan='2'><br><b style='color:{theme.hexs(theme.C('accent'))}'>{title}</b></td></tr>")
            for k, d in rows:
                html.append(f"<tr><td><b>{k}</b></td><td style='color:{theme.hexs(theme.mix(theme.C('text'), theme.C('background'), .25))}'>{d}</td></tr>")
        html.append("</table>")
        lab = QLabel("".join(html))
        lab.setTextFormat(Qt.RichText)
        lay.addWidget(scrolling(lab))
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        lay.addWidget(close)
        self.resize(520, 620)


class MainWindow(QMainWindow):
    def __init__(self, path: str | None = None):
        super().__init__()
        self.doc = Doc(self)
        self.player, self.preview = Player(self), Player(self)
        self.play_pos = 0.0  # seconds: where playback starts / resumes
        self.loop = False
        self._pcm: bytes | None = None
        self._dur = 0.0
        self._clip_status = ""

        self.view = RollView(self.doc)
        self.roll = self.view.roll
        self.tracks = TracksPanel(self.doc)
        self.inspector = TrackInspector(self.doc)
        self.waves = WavesPanel(self.doc)
        self.songp = SongPanel(self.doc)

        tabs = QTabWidget()
        tabs.addTab(scrolling(self.inspector), "Track")
        tabs.addTab(self.waves, "Waves")
        tabs.addTab(self.songp, "Song")
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(6, 6, 0, 6)
        ll.addWidget(self.tracks)
        split = QSplitter()
        split.addWidget(left)
        split.addWidget(self.view)
        split.addWidget(tabs)
        split.setStretchFactor(1, 1)
        split.setSizes([190, 800, 320])
        split.setCollapsible(1, False)
        self.setCentralWidget(split)

        self.hint = QLabel(HINTS["draw"])
        self.info = QLabel("")
        self.statusBar().addWidget(self.hint, 1)
        self.statusBar().addPermanentWidget(self.info)

        self._build_actions()
        self._build_toolbar()

        # wiring
        self.doc.changed.connect(self._on_changed)
        self.doc.structure.connect(self._on_structure)
        self.tracks.activated.connect(self._on_track)
        self.tracks.mutesChanged.connect(self._on_changed)
        self.roll.seekRequested.connect(self.seek)
        self.roll.previewRequested.connect(self.audition)
        self.roll.info.connect(lambda s: self.info.setText(s))
        self.roll.selectionChanged.connect(self._update_actions)
        self.timer = QTimer(self, interval=16)
        self.timer.timeout.connect(self._tick)
        self.timer.start()
        self.restart = QTimer(self, singleShot=True, interval=250)
        self.restart.timeout.connect(self._restart_in_place)

        self.resize(1360, 800)
        if path:
            self.open_path(path)
        else:
            self.roll.fit_view()
        self._on_structure()
        self._refresh_title()

    # ---------------------------------------------------------------- actions
    def _act(self, text, slot, keys=None, checkable=False, tip=None, menu=None):
        a = QAction(text, self)
        a.setCheckable(checkable)
        if keys:
            a.setShortcuts([QKeySequence(k) for k in (keys if isinstance(keys, (list, tuple)) else [keys])])
        a.triggered.connect(slot)
        if tip:
            a.setToolTip(tip)
        self.addAction(a)
        if menu is not None:
            menu.addAction(a)
        return a

    def _build_actions(self):
        mb = self.menuBar()
        f, e, t, v, h = (mb.addMenu(n) for n in ("&File", "&Edit", "&Track", "&View", "&Help"))
        r = self.roll
        self.a_new = self._act("New", self.new_song, "Ctrl+N", menu=f)
        self.a_open = self._act("Open…", self.open_dialog, "Ctrl+O", menu=f)
        self.a_save = self._act("Save", self.save, "Ctrl+S", menu=f)
        self.a_saveas = self._act("Save As…", self.save_as, "Ctrl+Shift+S", menu=f)
        f.addSeparator()
        self.a_export = self._act("Export WAV…", self.export_wav, "Ctrl+E", menu=f)
        f.addSeparator()
        self._act("Quit", self.close, "Ctrl+Q", menu=f)

        self.a_undo = self._act("Undo", self.undo, "Ctrl+Z", menu=e)
        self.a_redo = self._act("Redo", self.redo, ["Ctrl+Y", "Ctrl+Shift+Z"], menu=e)
        e.addSeparator()
        self._act("Select all", r.select_all, "Ctrl+A", menu=e)
        self._act("Deselect", lambda: r.set_selection([]), "Esc", menu=e)
        self.a_cut = self._act("Cut", r.cut, "Ctrl+X", menu=e)
        self.a_copy = self._act("Copy", r.copy, "Ctrl+C", menu=e)
        self._act("Paste at start point", lambda: r.paste(self._playhead_step()), "Ctrl+V", menu=e)
        self.a_dup = self._act("Duplicate", r.duplicate, "Ctrl+D", menu=e)
        self.a_del = self._act("Delete", r.delete_selected, ["Delete", "Backspace"], menu=e)
        e.addSeparator()
        self.a_quant = self._act("Quantize to grid", r.quantize, "Q", menu=e)
        self._act("Octave up", lambda: r.transpose(12), "Shift+Up", menu=e)
        self._act("Octave down", lambda: r.transpose(-12), "Shift+Down", menu=e)
        for name, keys, ds, dp in (("Nudge left", "Left", -1, 0), ("Nudge right", "Right", 1, 0),
                                   ("Nudge up", "Up", 0, 1), ("Nudge down", "Down", 0, -1),
                                   ("Nudge left a beat", "Ctrl+Left", -4, 0), ("Nudge right a beat", "Ctrl+Right", 4, 0)):
            self._act(name, lambda _=False, ds=ds, dp=dp: r.move_selection(ds, dp), keys, menu=e)

        self._act("Add track", self.tracks.add_track, "Ctrl+T", menu=t)
        self._act("Mute / unmute", self.tracks.mute.click, "M", menu=t)
        self._act("Solo / unsolo", self.tracks.solob.click, "Shift+M", menu=t)
        self._act("Previous track", lambda: self.tracks.list.setCurrentRow(max(0, self.tracks.current - 1)), "PgUp", menu=t)
        self._act("Next track", lambda: self.tracks.list.setCurrentRow(self.tracks.current + 1), "PgDown", menu=t)

        self._act("Zoom in", lambda: r.zoom(1.25, 1.0), ["Ctrl+=", "Ctrl++"], menu=v)
        self._act("Zoom out", lambda: r.zoom(0.8, 1.0), "Ctrl+-", menu=v)
        self.a_follow = self._act("Follow playhead", self._set_follow, "F", checkable=True, menu=v)
        self.a_follow.setChecked(True)
        self._act("Finer grid", lambda: self._step_snap(-1), "[", menu=v)
        self._act("Coarser grid", lambda: self._step_snap(1), "]", menu=v)
        self._act("Keybinds…", self.show_keys, "F1", menu=h)

        self.a_play = self._act("Play", self.toggle_play, "Space")
        self.a_stop = self._act("Stop", self.stop, ["Return", "Enter"])
        self.a_home = self._act("Go to start", lambda: self.seek(0), "Home")
        self.a_loop = self._act("Loop", self._set_loop, "L", checkable=True)
        self.a_draw = self._act("Draw", lambda: self.set_tool("draw"), "D", checkable=True)
        self.a_select = self._act("Select", lambda: self.set_tool("select"), "S", checkable=True)
        grp = QActionGroup(self)
        for a in (self.a_draw, self.a_select):
            grp.addAction(a)
        self.a_draw.setChecked(True)

    def _tool_button(self, action, text, tip):
        from PySide6.QtWidgets import QToolButton
        b = QToolButton()
        b.setDefaultAction(action)
        b.setText(text)
        b.setToolTip(tip)
        b.setFocusPolicy(Qt.NoFocus)
        b.setToolButtonStyle(Qt.ToolButtonTextOnly)
        return b

    def _build_toolbar(self):
        tb = QToolBar("Main")
        tb.setMovable(False)
        self.addToolBar(tb)
        self.play_btn = self._tool_button(self.a_play, "▶  Play", "Play / pause (Space)")
        self.play_btn.setProperty("accent", True)
        self.a_play.setText("▶  Play")
        tb.addWidget(self.play_btn)
        for act, text, tip in ((self.a_stop, "■  Stop", "Stop (Enter)"), (self.a_loop, "Loop", "Loop (L)")):
            act.setText(text)
            tb.addWidget(self._tool_button(act, text, tip))
        tb.addSeparator()
        self.a_draw.setText("Draw")
        self.a_select.setText("Select")
        tb.addWidget(self._tool_button(self.a_draw, "Draw", "Draw tool (D): click to place, drag to move/resize"))
        tb.addWidget(self._tool_button(self.a_select, "Select", "Select tool (S): box select, scroll to transpose"))
        tb.addSeparator()
        tb.addWidget(QLabel(" BPM "))
        self.bpm = QSpinBox()
        self.bpm.setRange(1, 999)
        self.bpm.setFocusPolicy(Qt.ClickFocus)
        self.bpm.valueChanged.connect(self._bpm_changed)
        tb.addWidget(self.bpm)
        tb.addWidget(QLabel("  Grid "))
        self.snap = QComboBox()
        for name, _ in SNAPS:
            self.snap.addItem(name)
        self.snap.setFocusPolicy(Qt.NoFocus)
        self.snap.currentIndexChanged.connect(lambda i: self._apply_snap(i))
        tb.addWidget(self.snap)
        tb.addSeparator()
        tb.addWidget(self._tool_button(self.a_undo, "Undo", "Undo (Ctrl+Z)"))
        tb.addWidget(self._tool_button(self.a_redo, "Redo", "Redo (Ctrl+Y)"))
        tb.addSeparator()
        keys = QPushButton("Keys (F1)")
        keys.setFocusPolicy(Qt.NoFocus)
        keys.clicked.connect(self.show_keys)
        tb.addWidget(keys)

    # ---------------------------------------------------------------- tools / view state
    def set_tool(self, tool: str):
        self.roll.tool = tool
        self.a_draw.setChecked(tool == "draw")
        self.a_select.setChecked(tool == "select")
        self.hint.setText(HINTS[tool])
        self.roll.update()

    def _apply_snap(self, i):
        self.roll.snap = SNAPS[i][1]

    def _step_snap(self, d):
        self.snap.setCurrentIndex(max(0, min(len(SNAPS) - 1, self.snap.currentIndex() + d)))

    def _set_follow(self):
        self.roll.follow = self.a_follow.isChecked()

    def _set_loop(self):
        self.loop = self.a_loop.isChecked()

    def show_keys(self):
        KeysDialog(self).exec()

    def _on_track(self, i: int):
        self.roll.track = i
        self.roll.set_selection([])
        self.inspector.load(i)
        self.roll.update()

    def _update_actions(self):
        has = bool(self.roll.sel)
        for a in (self.a_cut, self.a_copy, self.a_dup, self.a_del, self.a_quant):
            a.setEnabled(has)

    # ---------------------------------------------------------------- document events
    def _on_structure(self):
        n = len(self.doc.song.tracks)
        self.roll.track = min(self.roll.track, n - 1)
        self.tracks.rebuild(self.roll.track)
        self.inspector.load(self.roll.track)
        self.waves.rebuild()
        self.bpm.blockSignals(True)
        self.bpm.setValue(max(1, min(999, self.doc.song.bpm)))
        self.bpm.blockSignals(False)
        self.roll.sel = {x for x in self.roll.sel if x in self.roll.notes}
        self._update_actions()

    def _on_changed(self):
        self._pcm = None
        self._update_actions()
        self.a_undo.setEnabled(self.doc.can_undo())
        self.a_redo.setEnabled(self.doc.can_redo())
        self._refresh_title()
        self.tracks.rebuild()
        if self.player.playing:
            self.restart.start()

    def _bpm_changed(self, v):
        self.doc.edit("bpm")
        self.doc.song.bpm = v
        self.doc.touch()

    def _refresh_title(self):
        name = self.doc.path.replace("\\", "/").split("/")[-1] if self.doc.path else "untitled"
        self.setWindowTitle(f"{name}{' *' if self.doc.dirty else ''} - baitdaw {__version__}")

    def undo(self):
        self.doc.undo()

    def redo(self):
        self.doc.redo()

    # ---------------------------------------------------------------- playback
    def _render(self) -> bytes:
        if self._pcm is None:
            audible = self.tracks.audible()
            mono = synth.render(self.doc.song, audible)
            self._pcm = synth.to_pcm16_stereo(mono)
            self._dur = len(mono) / synth.SR
        return self._pcm

    def _playhead_step(self) -> float:
        return self.play_pos / self.doc.song.step_seconds()

    def toggle_play(self):
        if self.player.playing:
            self.play_pos = self.player.position()
            self.player.stop()
            self._sync_play_button()
            return
        self._start(self.play_pos)

    def _start(self, pos: float):
        if not self.player.available:
            self.statusBar().showMessage(f"Audio unavailable: {self.player.error}", 5000)
            return
        pcm = self._render()
        if pos >= self._dur:
            pos = 0.0
        self.play_pos = pos
        self.player.play(pcm, pos)
        self.roll.playing = self.player.playing
        self._sync_play_button()

    def _restart_in_place(self):
        if self.player.playing:
            self._start(self.player.position())

    def stop(self):
        was = self.player.playing
        self.player.stop()
        if not was:
            self.play_pos = 0.0
        self._sync_play_button()
        self._show_playhead()

    def seek(self, step: float):
        self.play_pos = max(0.0, step * self.doc.song.step_seconds())
        if self.player.playing:
            self._start(self.play_pos)
        self._show_playhead()

    def _sync_play_button(self):
        playing = self.player.playing
        self.roll.playing = playing
        self.a_play.setText("❚❚  Pause" if playing else "▶  Play")

    def _show_playhead(self):
        pos = self.player.position() if self.player.playing else self.play_pos
        self.roll.set_playhead(pos / self.doc.song.step_seconds())

    def _tick(self):
        if self.player.playing:
            pos = self.player.position()
            if pos >= self._dur:
                self.player.stop()
                if self.loop:
                    self._start(0.0)
                else:
                    self.play_pos = 0.0
                    self._sync_play_button()
                    pos = 0.0
            self.roll.set_playhead(pos / self.doc.song.step_seconds())

    def audition(self, pitch: int, vel: int):
        if not self.preview.available or self.player.playing:
            return
        mono = synth.render_note(self.doc.song, self.roll.track, pitch, vel, 0.4)
        self.preview.play(synth.to_pcm16_stereo(mono))

    # ---------------------------------------------------------------- files
    def _maybe_discard(self) -> bool:
        if not self.doc.dirty:
            return True
        r = QMessageBox.question(self, "Unsaved changes", "Save changes first?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.save()
        return r == QMessageBox.Discard

    def new_song(self):
        if self._maybe_discard():
            self.player.stop()
            self.doc.replace(Song(), None)
            self.play_pos = 0.0
            self.roll.fit_view()

    def open_dialog(self):
        if not self._maybe_discard():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Open OMF", "", "OMF files (*.omf);;All files (*)")
        if path:
            self.open_path(path)

    def open_path(self, path: str):
        try:
            song = Song.load(path)
        except (OSError, OmfError) as ex:
            QMessageBox.warning(self, "Could not open file", str(ex))
            return
        if not song.waves:  # legal in the spec, but nothing could be edited or heard
            song.waves.append([255])
        if not song.tracks:
            song.tracks.append(Track())
        self.player.stop()
        self.doc.replace(song, path)
        self.play_pos = 0.0
        self.roll.fit_view()

    def save(self) -> bool:
        if not self.doc.path:
            return self.save_as()
        return self._write(self.doc.path)

    def save_as(self) -> bool:
        path, _ = QFileDialog.getSaveFileName(self, "Save OMF", self.doc.path or "song.omf", "OMF files (*.omf)")
        if not path:
            return False
        if not path.lower().endswith(".omf"):
            path += ".omf"
        return self._write(path)

    def _write(self, path: str) -> bool:
        try:
            self.doc.song.save(path)
        except (OSError, OmfError) as ex:
            QMessageBox.warning(self, "Could not save file", str(ex))
            return False
        self.doc.path, self.doc.dirty = path, False
        self._refresh_title()
        self.statusBar().showMessage(f"Saved {len(self.doc.song.to_bytes())} bytes", 4000)
        return True

    def export_wav(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export WAV", "song.wav", "WAV files (*.wav)")
        if not path:
            return
        mono = synth.render(self.doc.song, self.tracks.audible())
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(synth.SR)
            w.writeframes(synth.to_pcm16_mono(mono))
        self.statusBar().showMessage(f"Exported {path}", 4000)

    def showEvent(self, e):
        super().showEvent(e)
        if not getattr(self, "_shown", False):  # centre the view now that real size is known
            self._shown = True
            self.roll.fit_view()

    def closeEvent(self, e):
        if self._maybe_discard():
            self.player.stop()
            self.preview.stop()
            e.accept()
        else:
            e.ignore()
