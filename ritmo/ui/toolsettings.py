"""Maya's Tool Settings: one panel showing the options of the current tool (Sculpt, Paint Skin Weights,
Grease Pencil). Double-clicking a tool's shelf button or the Tool Settings icon of the Status Line opens it."""
from PySide6 import QtCore, QtWidgets


class ToolSettings(QtWidgets.QWidget):
    PAGES = ("Sculpt", "Paint Skin Weights", "Grease Pencil")
    TOOL_PAGE = {"sculpt": "Sculpt", "skinpaint": "Paint Skin Weights", "pencil": "Grease Pencil"}

    def __init__(self, app, pages):
        super().__init__()
        self.app = app
        lay = QtWidgets.QVBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(0)
        self.title = QtWidgets.QLabel()
        self.title.setObjectName("aeSection")
        self.title.setContentsMargins(6, 3, 6, 3)
        lay.addWidget(self.title)
        self.stack = QtWidgets.QStackedWidget()
        lay.addWidget(self.stack, 1)
        empty = QtWidgets.QLabel("The current tool has no settings.\n\nTool settings appear here for the\n"
                                 "Sculpt, Paint Skin Weights and Grease Pencil tools.")
        empty.setAlignment(QtCore.Qt.AlignCenter)
        empty.setStyleSheet("color: #9a9a9a;")
        self.stack.addWidget(empty)
        self.pages = {}
        for name, w in pages.items():
            scroll = QtWidgets.QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
            scroll.setWidget(w)
            self.stack.addWidget(scroll)
            self.pages[name] = scroll
        self.show_page(None)

    def current(self):
        for name, w in self.pages.items():
            if self.stack.currentWidget() is w:
                return name
        return None

    def show_page(self, name):
        w = self.pages.get(name)
        self.stack.setCurrentWidget(w if w is not None else self.stack.widget(0))
        self.title.setText("  %s Tool" % name if w is not None else "  Tool Settings")

    def for_tool(self, tool):
        self.show_page(self.TOOL_PAGE.get(tool))
