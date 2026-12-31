import ctypes, sys
from pathlib import Path
import qtawesome as qta
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QFontDatabase, QFont, QIcon, QPixmap
from PySide6.QtWidgets import *
import engine

BASE = Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "assets"
STYLE = """
QWidget{background:#12141c;color:#eceef8;font-size:14px}
QLabel,QCheckBox{background:transparent}
#panel{background:#1b1e2b;border-radius:18px} #panel QWidget{background:transparent}
#drop{background:#171a26;border:2px dashed #3a3f5c;border-radius:24px}
#drop[active="true"]{border-color:#4fe3c1;background:#172329}
#drop QLabel{border:0} #title{font-size:26px;font-weight:900} #muted{color:#9298b5}
QComboBox{background:#252939;border:1px solid #343950;border-radius:10px;padding:8px 12px}
QComboBox:focus,QPushButton:focus{border:1px solid #4fe3c1}
QComboBox QAbstractItemView{background:#252939;selection-background-color:#7565f2}
QPushButton{background:#252939;border:1px solid #343950;border-radius:12px;padding:11px 18px;font-weight:700}
QPushButton:hover{background:#30354a}
QPushButton#main{background:#7565f2;border-color:#7565f2} QPushButton#main:hover{background:#8a7cff}
QPushButton:disabled{background:#1f2230;color:#5d6280;border-color:#272b3c}
QProgressBar{background:#252939;border:0;border-radius:4px;max-height:8px}
QProgressBar::chunk{background:#4fe3c1;border-radius:4px}
"""

class Worker(QThread):
    report = Signal(str, int)
    failed = Signal(str)
    def __init__(self, *args):
        super().__init__(); self.args = args
    def run(self):
        try:
            engine.launch(*self.args, self.report.emit)
        except Exception as e:
            self.failed.emit(str(e))

def label(text, name=""):
    w = QLabel(text); w.setObjectName(name); w.setWordWrap(True); w.setAlignment(Qt.AlignCenter)
    return w

def button(text, icon, slot, name=""):
    b = QPushButton(qta.icon(icon, color="#eceef8"), "  " + text)
    b.setObjectName(name); b.setCursor(Qt.PointingHandCursor); b.clicked.connect(slot)
    return b

class Drop(QFrame):
    picked = Signal(str)
    def __init__(self):
        super().__init__(); self.setObjectName("drop"); self.setAcceptDrops(True)
        self.setMinimumSize(300, 280)
        box = QVBoxLayout(self); box.setContentsMargins(24, 24, 24, 24); box.addStretch()
        logo = label(""); logo.setPixmap(QIcon(str(BASE / "icon.svg")).pixmap(112, 112))
        self.name = label("اسحب ملف APK هنا", "title")
        self.hint = label("أو اختره من جهازك", "muted")
        self.pick = button("اختيار ملف", "fa6s.folder-open", self.browse)
        for w in (logo, self.name, self.hint):
            box.addWidget(w)
        box.addWidget(self.pick, 0, Qt.AlignCenter); box.addStretch()
    def browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "اختيار تطبيق", "", "APK (*.apk)")
        if path: self.picked.emit(path)
    def glow(self, on):
        self.setProperty("active", on); self.style().unpolish(self); self.style().polish(self)
    def dragEnterEvent(self, e):
        if any(u.toLocalFile().lower().endswith(".apk") for u in e.mimeData().urls()):
            e.acceptProposedAction(); self.glow(True)
    def dragLeaveEvent(self, e):
        self.glow(False)
    def dropEvent(self, e):
        self.glow(False)
        for u in e.mimeData().urls():
            if u.toLocalFile().lower().endswith(".apk"):
                return self.picked.emit(u.toLocalFile())

class Window(QWidget):
    def __init__(self):
        super().__init__(); self.apk = None; self.worker = None
        self.setWindowTitle("ZERO Emulator"); self.resize(940, 600); self.setMinimumSize(420, 560)
        self.body = QBoxLayout(QBoxLayout.LeftToRight, self)
        self.body.setContentsMargins(18, 18, 18, 18); self.body.setSpacing(18)
        self.drop = Drop(); self.drop.picked.connect(self.choose)
        panel = QFrame(); panel.setObjectName("panel")
        side = QVBoxLayout(panel); side.setContentsMargins(20, 20, 20, 20); side.setSpacing(10)
        side.addWidget(label("ZERO Emulator", "title"))
        self.profile = QComboBox(); self.profile.addItems(engine.PROFILES); self.profile.setCurrentIndex(1)
        self.mode = QComboBox()
        self.mode.addItem("خفيف بدون خدمات جوجل", "default")
        self.mode.addItem("توافق ARM (أثقل)", "google_apis")
        for text, w in (("الأداء", self.profile), ("النظام", self.mode)):
            side.addWidget(QLabel(text)); side.addWidget(w)
        side.addStretch()
        self.status = label("جاهز", "muted"); self.bar = QProgressBar(); self.bar.setTextVisible(False)
        self.bar.setValue(0)
        self.go = button("تشغيل التطبيق", "fa6s.play", self.start, "main"); self.go.setEnabled(False)
        self.halt = button("إيقاف المحاكي", "fa6s.stop", self.stop)
        for w in (self.status, self.bar, self.go, self.halt):
            side.addWidget(w)
        self.panel = panel
        self.body.addWidget(self.drop, 1); self.body.addWidget(panel)
    def resizeEvent(self, e):
        narrow = self.width() < 720
        self.body.setDirection(QBoxLayout.TopToBottom if narrow else QBoxLayout.LeftToRight)
        self.panel.setMaximumWidth(16777215 if narrow else 300)
        self.panel.setMinimumWidth(0 if narrow else 300)
    def choose(self, path):
        if self.worker and self.worker.isRunning(): return
        self.apk = path; self.drop.name.setText(Path(path).name)
        self.drop.hint.setText(f"{Path(path).stat().st_size / 1048576:.1f} ميجابايت")
        self.go.setEnabled(True)
    def start(self):
        tag = self.mode.currentData()
        if engine.missing(tag) and QMessageBox.question(self, "تنزيل محرك أندرويد",
                "سيتم تنزيل مكونات أندرويد من جوجل (عدة جيجابايت بعد فك الضغط).\n"
                "بالمتابعة أنت توافق على ترخيص Android SDK:\n"
                "developer.android.com/studio/terms") != QMessageBox.Yes:
            return
        self.busy(True)
        self.worker = Worker(self.apk, tag, self.profile.currentText())
        self.worker.report.connect(self.progress); self.worker.failed.connect(self.error)
        self.worker.finished.connect(lambda: self.busy(False)); self.worker.start()
    def busy(self, on):
        for w in (self.go, self.halt, self.profile, self.mode, self.drop.pick):
            w.setEnabled(not on)
    def progress(self, text, value):
        self.status.setText(text); self.bar.setRange(0, 0 if value < 0 else 100)
        self.bar.setValue(max(value, 0))
    def error(self, text):
        self.progress("تعذّر التشغيل", 0); QMessageBox.warning(self, "ZERO Emulator", text)
    def stop(self):
        engine.stop(); self.progress("تم إيقاف المحاكي", 0)
    def closeEvent(self, e):
        if self.worker and self.worker.isRunning():
            QMessageBox.information(self, "ZERO Emulator", "انتظر حتى تنتهي العملية الحالية.")
            return e.ignore()
        engine.stop(); e.accept()

if __name__ == "__main__":
    app = QApplication(sys.argv); app.setLayoutDirection(Qt.RightToLeft)
    families = []
    for f in BASE.glob("*.ttf"):
        families += QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(str(f)))
    if families: app.setFont(QFont(families[0]))
    app.setStyle("Fusion"); app.setStyleSheet(STYLE)
    app.setWindowIcon(QIcon(str(BASE / "icon.svg")))
    win = Window(); win.show()
    if sys.platform == "win32":
        ctypes.windll.dwmapi.DwmSetWindowAttribute(int(win.winId()), 20, ctypes.byref(ctypes.c_int(1)), 4)
    sys.exit(app.exec())
