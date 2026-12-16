import ctypes
import os
import sys
import traceback

if getattr(sys, "frozen", False):
    meipass = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    qt_plugins = os.path.join(meipass, "PySide6", "plugins")
    if os.path.isdir(qt_plugins):
        os.environ["QT_PLUGIN_PATH"] = qt_plugins
        os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = os.path.join(qt_plugins, "platforms")
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    for p in (os.path.join(BASE_DIR, "libs"), r"D:\1谷歌cli\pylibs"):
        if os.path.isdir(p) and p not in sys.path:
            sys.path.insert(0, p)

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from app.ui_main import MainWindow
from app.win_input import enable_dpi_awareness


def main():
    enable_dpi_awareness()
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    try:
        main()
    except Exception:
        err = traceback.format_exc()
        log_dir = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
        try:
            with open(os.path.join(log_dir, "error.log"), "w", encoding="utf-8") as f:
                f.write(err)
        except Exception:
            pass
        ctypes.windll.user32.MessageBoxW(0, err[:1000], "微光点击启动异常", 0x10)
