"""Headless UI tests (offscreen Qt, no audio)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("BAITDAW_NO_AUDIO", "1")
pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QWheelEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from baitdaw import theme  # noqa: E402
from baitdaw.mainwindow import MainWindow  # noqa: E402
from baitdaw.omf import Song  # noqa: E402


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    theme.apply(a)
    return a


@pytest.fixture()
def win(app):
    w = MainWindow()
    w.resize(1200, 760)
    w.show()
    app.processEvents()
    w.roll.set_view(x0=0.0, top=72.0)
    return w


def pos_of(roll, step, pitch):
    return QPoint(int(roll.x_of(step + 0.5)), int(roll.y_of(pitch) + roll.sy / 2))


def click(roll, step, pitch, mods=Qt.NoModifier):
    QTest.mouseClick(roll, Qt.LeftButton, mods, pos_of(roll, step, pitch))


def wheel(roll, pt, delta, mods=Qt.NoModifier):
    ev = QWheelEvent(QPointF(pt), QPointF(pt), QPoint(0, 0), QPoint(0, delta), Qt.NoButton, mods,
                     Qt.NoScrollPhase, False)
    roll.wheelEvent(ev)


def test_place_note_and_inherit_length_velocity(win):
    r = win.roll
    click(r, 0, 60)
    assert [(n.start, n.length, n.semitone, n.velocity) for n in r.notes] == [(0, 4, 60, 200)]
    # change velocity of the first note by scrolling on it -> next note copies it
    wheel(r, pos_of(r, 1, 60), 120)
    assert r.notes[0].velocity == 208
    click(r, 8, 62)
    assert (r.notes[1].length, r.notes[1].velocity) == (4, 208)
    # resize first note by dragging its right edge -> last length changes
    n = r.notes[0]
    edge = QPoint(int(r.x_of(n.start + n.length)) - 2, int(r.y_of(60) + 4))
    QTest.mousePress(r, Qt.LeftButton, Qt.NoModifier, edge)
    QTest.mouseMove(r, QPoint(int(r.x_of(6)) - 1, edge.y()))
    QTest.mouseRelease(r, Qt.LeftButton, Qt.NoModifier, QPoint(int(r.x_of(6)) - 1, edge.y()))
    assert n.length == 6 and r.last_len == 6
    click(r, 20, 64)
    assert r.notes[-1].length == 6


def test_move_drag_and_undo(win):
    r = win.roll
    click(r, 4, 60)
    n = r.notes[0]
    a, b = pos_of(r, 5, 60), pos_of(r, 9, 64)
    QTest.mousePress(r, Qt.LeftButton, Qt.NoModifier, a)
    QTest.mouseMove(r, b)
    QTest.mouseRelease(r, Qt.LeftButton, Qt.NoModifier, b)
    assert (n.start, n.semitone) == (8, 64)
    win.undo()
    assert (r.notes[0].start, r.notes[0].semitone) == (4, 60)
    win.undo()
    assert r.notes == []
    win.redo()
    assert len(r.notes) == 1


def test_right_click_deletes(win):
    r = win.roll
    click(r, 0, 60)
    QTest.mouseClick(r, Qt.RightButton, Qt.NoModifier, pos_of(r, 1, 60))
    assert r.notes == []


def test_select_box_and_scroll_transposes(win):
    r = win.roll
    for s, p in ((0, 60), (4, 62), (8, 64), (40, 70)):
        click(r, s, p)
    win.set_tool("select")
    a, b = QPoint(int(r.x_of(-0.5)) + 5, int(r.y_of(66))), pos_of(r, 11, 58)
    QTest.mousePress(r, Qt.LeftButton, Qt.NoModifier, QPoint(int(r.x_of(0)) - 0 + 1, int(r.y_of(66))))
    QTest.mouseMove(r, b)
    QTest.mouseRelease(r, Qt.LeftButton, Qt.NoModifier, b)
    assert len(r.sel) == 3
    before = sorted(n.semitone for n in r.sel)
    wheel(r, pos_of(r, 30, 66), 120)
    assert sorted(n.semitone for n in r.sel) == [p + 1 for p in before]
    wheel(r, pos_of(r, 30, 66), -240)
    assert sorted(n.semitone for n in r.sel) == [p - 1 for p in before]
    assert [n.semitone for n in r.notes if n not in r.sel] == [70]


def test_keyboard_actions(win):
    r = win.roll
    click(r, 0, 60)
    win.set_tool("select")
    r.select_all()
    QTest.keyClick(win, Qt.Key_Right)
    QTest.keyClick(win, Qt.Key_Up, Qt.ShiftModifier)
    assert (r.notes[0].start, r.notes[0].semitone) == (1, 72)
    r.copy()
    r.paste(16)
    assert len(r.notes) == 2 and r.notes[1].start == 16
    r.delete_selected()
    assert len(r.notes) == 1


def test_save_load_roundtrip(win, tmp_path):
    r = win.roll
    click(r, 0, 60)
    click(r, 4, 64)
    path = str(tmp_path / "t.omf")
    assert win._write(path)
    win2 = MainWindow(path)
    assert len(win2.doc.song.tracks[0].notes) == 2
    assert Song.load(path).tracks[0].notes[1].semitone == 64


def test_render_with_ui_song(win):
    r = win.roll
    click(r, 0, 60)
    pcm = win._render()
    assert len(pcm) > 1000


def test_palette_text_inversion():
    for k in ("primary", "secondary", "background"):
        assert theme.contrast(theme.on(theme.C(k)), theme.C(k)) >= 4.5
    assert theme.on(theme.C("accent")).name() == theme.TEXT_DARK
    assert theme.on(theme.C("background")).name() == "#ffffff"
