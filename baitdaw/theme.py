"""Dark, muted theme. Palette roles: text, background, primary, secondary, accent."""

from __future__ import annotations

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

PALETTE = {
    "text": "#ffffff",
    "background": "#262a31",
    "primary": "#4a6a90",
    "secondary": "#363c47",
    "accent": "#d6a65e",
}
TEXT_DARK = "#15171b"  # darkened text colour, used on light surfaces


def C(name: str) -> QColor:
    return QColor(PALETTE.get(name, name))


def mix(a, b, t: float) -> QColor:
    a, b = QColor(a), QColor(b)
    return QColor(
        round(a.red() + (b.red() - a.red()) * t),
        round(a.green() + (b.green() - a.green()) * t),
        round(a.blue() + (b.blue() - a.blue()) * t),
    )


def _lum(c: QColor) -> float:
    def ch(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(c.red()) + 0.7152 * ch(c.green()) + 0.0722 * ch(c.blue())


def contrast(a, b) -> float:
    la, lb = sorted((_lum(QColor(a)), _lum(QColor(b))), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def on(bg) -> QColor:
    """Text colour for a given surface: palette text, or its darkened version when
    the surface is too light for white text."""
    bg = QColor(bg)
    light, dark = C("text"), QColor(TEXT_DARK)
    return light if contrast(light, bg) >= contrast(dark, bg) or contrast(light, bg) >= 4.5 else dark


def hexs(c) -> str:
    return QColor(c).name()


def stylesheet() -> str:
    bg, sec, pri, acc, txt = (C(k) for k in ("background", "secondary", "primary", "accent", "text"))
    hover = mix(sec, txt, 0.10)
    border = mix(sec, txt, 0.16)
    dim = mix(txt, bg, 0.45)
    deep = mix(bg, QColor("#000000"), 0.25)
    return f"""
* {{ outline: 0; }}
QWidget {{ background: {hexs(bg)}; color: {hexs(txt)}; }}
QMainWindow, QDialog {{ background: {hexs(bg)}; }}
QToolTip {{ background: {hexs(sec)}; color: {hexs(on(sec))}; border: 1px solid {hexs(border)}; }}
QMenuBar {{ background: {hexs(bg)}; }}
QMenuBar::item:selected, QMenu::item:selected {{ background: {hexs(pri)}; color: {hexs(on(pri))}; }}
QMenu {{ background: {hexs(sec)}; border: 1px solid {hexs(border)}; padding: 4px; }}
QMenu::item {{ padding: 4px 22px 4px 18px; background: transparent; }}
QMenu::separator {{ height: 1px; background: {hexs(border)}; margin: 4px 6px; }}
QToolBar {{ background: {hexs(bg)}; border: 0; spacing: 6px; padding: 4px; }}
QToolBar QLabel {{ background: transparent; color: {hexs(dim)}; }}
QPushButton, QToolButton {{
  background: {hexs(sec)}; color: {hexs(on(sec))}; border: 1px solid {hexs(border)};
  border-radius: 4px; padding: 4px 10px; }}
QPushButton:hover, QToolButton:hover {{ background: {hexs(hover)}; }}
QPushButton:pressed, QToolButton:pressed {{ background: {hexs(deep)}; }}
QPushButton:checked, QToolButton:checked {{
  background: {hexs(pri)}; color: {hexs(on(pri))}; border-color: {hexs(pri)}; }}
QPushButton[accent="true"], QToolButton[accent="true"] {{
  background: {hexs(acc)}; color: {hexs(on(acc))}; border-color: {hexs(acc)}; }}
QPushButton:disabled, QToolButton:disabled {{ color: {hexs(dim)}; }}
QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {{
  background: {hexs(sec)}; color: {hexs(txt)}; border: 1px solid {hexs(border)};
  border-radius: 4px; padding: 3px 6px; selection-background-color: {hexs(pri)};
  selection-color: {hexs(on(pri))}; }}
QComboBox QAbstractItemView {{ background: {hexs(sec)}; selection-background-color: {hexs(pri)};
  selection-color: {hexs(on(pri))}; border: 1px solid {hexs(border)}; }}
QComboBox::drop-down {{ border: 0; width: 18px; }}
QSpinBox:disabled, QComboBox:disabled {{ color: {hexs(dim)}; }}
QListWidget {{ background: {hexs(deep)}; border: 1px solid {hexs(border)}; border-radius: 4px; }}
QListWidget::item {{ padding: 5px 6px; background: transparent; }}
QListWidget::item:selected {{ background: {hexs(pri)}; color: {hexs(on(pri))}; }}
QTabWidget::pane {{ border: 1px solid {hexs(border)}; border-radius: 4px; top: -1px; }}
QTabBar::tab {{ background: {hexs(bg)}; color: {hexs(dim)}; padding: 6px 12px;
  border: 1px solid {hexs(border)}; border-bottom: 0; margin-right: 2px;
  border-top-left-radius: 4px; border-top-right-radius: 4px; }}
QTabBar::tab:selected {{ background: {hexs(sec)}; color: {hexs(on(sec))}; }}
QSlider::groove:horizontal {{ height: 4px; background: {hexs(sec)}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {hexs(pri)}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {hexs(txt)}; width: 12px; margin: -5px 0; border-radius: 6px; }}
QScrollBar {{ background: {hexs(bg)}; }}
QScrollBar:horizontal {{ height: 12px; }} QScrollBar:vertical {{ width: 12px; }}
QScrollBar::handle {{ background: {hexs(sec)}; border-radius: 5px; min-width: 24px; min-height: 24px; }}
QScrollBar::handle:hover {{ background: {hexs(hover)}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QStatusBar {{ background: {hexs(deep)}; color: {hexs(dim)}; }}
QStatusBar QLabel {{ background: transparent; }}
QLabel[dim="true"] {{ color: {hexs(dim)}; background: transparent; }}
QGroupBox {{ border: 1px solid {hexs(border)}; border-radius: 4px; margin-top: 10px; padding-top: 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 8px; color: {hexs(dim)}; }}
QSplitter::handle {{ background: {hexs(bg)}; }}
"""


def apply(app: QApplication) -> None:
    app.setStyle("Fusion")
    bg, sec, pri, txt = C("background"), C("secondary"), C("primary"), C("text")
    p = QPalette()
    p.setColor(QPalette.Window, bg)
    p.setColor(QPalette.WindowText, txt)
    p.setColor(QPalette.Base, mix(bg, QColor("#000000"), 0.25))
    p.setColor(QPalette.AlternateBase, bg)
    p.setColor(QPalette.Text, txt)
    p.setColor(QPalette.Button, sec)
    p.setColor(QPalette.ButtonText, txt)
    p.setColor(QPalette.Highlight, pri)
    p.setColor(QPalette.HighlightedText, on(pri))
    p.setColor(QPalette.ToolTipBase, sec)
    p.setColor(QPalette.ToolTipText, txt)
    p.setColor(QPalette.PlaceholderText, mix(txt, bg, 0.5))
    app.setPalette(p)
    app.setStyleSheet(stylesheet())
