"""Foxo 入口：python -m foxo（专注日语 → 简体中文游戏原地翻译，启动直达主界面）"""

import sys
import subprocess

RESTART_EXIT_CODE = 1001


def _set_windows_app_id(app_id='Foxo.OverlayTranslator'):
    """为 Windows 进程注册独立 AppUserModelID，避免任务栏聚合显示为 Python 默认图标"""
    if sys.platform != 'win32':
        return False
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(str(app_id))
        return True
    except Exception:
        return False


def main():
    _set_windows_app_id()
    from PySide6.QtWidgets import QApplication
    from foxo.logo import load_logo_icon
    from foxo.ui.settings_window import SettingsWindow
    from foxo.ui.widgets import apply_light_theme

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setStyle('Fusion')
    apply_light_theme(app)
    app.setWindowIcon(load_logo_icon(256))

    window = SettingsWindow()
    window.show()
    exit_code = app.exec()
    if exit_code == RESTART_EXIT_CODE:
        if getattr(sys, 'frozen', False):
            subprocess.Popen([sys.executable] + sys.argv[1:])
        else:
            subprocess.Popen([sys.executable, '-m', 'foxo'] + sys.argv[1:])
        sys.exit(0)
    sys.exit(exit_code)


if __name__ == '__main__':
    main()
