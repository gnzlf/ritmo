"""Maya-like look: the greys, field colours and selection blue of Autodesk Maya's default UI theme,
so animators coming from Maya find their way around immediately."""

BG = "#444444"          # windows / panels
BG_DARK = "#373737"     # docks, menus, tool bars
FIELD = "#2b2b2b"       # editable fields, lists, trees
TEXT = "#c8c8c8"
TEXT_DIM = "#9a9a9a"
SEL = "#5285a6"         # Maya selection / highlight blue
BUTTON = "#5d5d5d"
BORDER = "#2a2a2a"

# channel box (Maya colours)
KEYED_ON = (221, 114, 122)      # key on the current frame
KEYED = (176, 76, 86)           # animated, no key here
CHANGED = (232, 183, 85)        # edited but not keyed yet
LOCKED = (92, 104, 116)

STYLE = """
QWidget { background: %(BG)s; color: %(TEXT)s; font-family: "Segoe UI", "Arial"; font-size: 12px; }
QMainWindow::separator { background: %(BORDER)s; width: 3px; height: 3px; }
QMenuBar { background: %(BG)s; border-bottom: 1px solid %(BORDER)s; }
QMenuBar::item { padding: 3px 8px; background: transparent; }
QMenuBar::item:selected { background: %(SEL)s; color: white; }
QMenu { background: %(BG_DARK)s; border: 1px solid %(BORDER)s; padding: 2px; }
QMenu::item { padding: 3px 24px 3px 20px; }
QMenu::item:selected { background: %(SEL)s; color: white; }
QMenu::separator { height: 1px; background: #555; margin: 3px 6px; }
QToolBar { background: %(BG)s; border: none; spacing: 3px; padding: 2px; }
QToolButton { padding: 3px 7px; border: 1px solid transparent; border-radius: 2px; background: transparent; }
QToolButton:hover { border: 1px solid #6a6a6a; }
QToolButton:checked { background: %(SEL)s; color: white; }
QPushButton { background: %(BUTTON)s; border: 1px solid %(BORDER)s; padding: 3px 9px; border-radius: 2px; }
QPushButton:hover { background: #6a6a6a; }
QPushButton:pressed, QPushButton:checked { background: %(SEL)s; color: white; }
QTableWidget, QTreeWidget, QListWidget, QTreeView, QListView, QTableView {
    background: %(FIELD)s; alternate-background-color: #303030; border: 1px solid %(BORDER)s;
    selection-background-color: %(SEL)s; selection-color: white; outline: none; }
QHeaderView::section { background: %(BG)s; color: %(TEXT)s; border: none; border-right: 1px solid %(BORDER)s; padding: 3px; }
QDockWidget { titlebar-close-icon: none; }
QDockWidget::title { background: %(BG_DARK)s; padding: 4px 6px; text-align: left; border-bottom: 1px solid %(BORDER)s; }
QTabBar::tab { background: %(BG_DARK)s; color: %(TEXT_DIM)s; padding: 4px 10px; border: 1px solid %(BORDER)s; border-bottom: none; }
QTabBar::tab:selected { background: %(BG)s; color: %(TEXT)s; }
QSpinBox, QDoubleSpinBox, QLineEdit, QComboBox { background: %(FIELD)s; border: 1px solid %(BORDER)s; padding: 2px 4px;
    selection-background-color: %(SEL)s; border-radius: 1px; }
QComboBox QAbstractItemView { background: %(BG_DARK)s; selection-background-color: %(SEL)s; }
QCheckBox::indicator, QRadioButton::indicator { width: 13px; height: 13px; }
QSlider::groove:horizontal { height: 4px; background: %(FIELD)s; border-radius: 2px; }
QSlider::handle:horizontal { background: #bdbdbd; width: 10px; margin: -5px 0; border-radius: 2px; }
QScrollBar:vertical { background: %(BG_DARK)s; width: 12px; margin: 0; }
QScrollBar::handle:vertical { background: #5d5d5d; min-height: 20px; border-radius: 3px; margin: 2px; }
QScrollBar:horizontal { background: %(BG_DARK)s; height: 12px; margin: 0; }
QScrollBar::handle:horizontal { background: #5d5d5d; min-width: 20px; border-radius: 3px; margin: 2px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QStatusBar { background: %(BG)s; color: %(TEXT_DIM)s; border-top: 1px solid %(BORDER)s; }
QToolTip { background: #ffffdc; color: black; border: 1px solid #777; }
QSplitter::handle { background: %(BORDER)s; }
""" % dict(BG=BG, BG_DARK=BG_DARK, FIELD=FIELD, TEXT=TEXT, TEXT_DIM=TEXT_DIM, SEL=SEL, BUTTON=BUTTON, BORDER=BORDER)
