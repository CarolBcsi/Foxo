"""Foxo 入口：python -m foxo（专注日语 → 简体中文游戏原地翻译，启动直达主界面）"""

import sys
import subprocess

RESTART_EXIT_CODE = 1001
ELEVATION_RETRY_FLAG = '--foxo-elevated'


def _show_admin_required_notice():
    """在非管理员权限且用户取消或提权失败时弹出系统提示框"""
    if sys.platform != 'win32':
        return
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(
            None,
            'Foxo 必须以管理员身份运行，请允许系统管理员授权后重试。',
            'Foxo',
            0x00000030,  # MB_OK | MB_ICONWARNING
        )
    except Exception:
        pass


def ensure_admin_privileges(argv=None):
    """强制要求以管理员权限启动；已提权返回 None，否则尝试提权或拒绝启动并返回退出码"""
    if sys.platform != 'win32':
        return None
    args = sys.argv if argv is None else argv
    already_retried = False
    if isinstance(args, list):
        while ELEVATION_RETRY_FLAG in args:
            args.remove(ELEVATION_RETRY_FLAG)
            already_retried = True

    from foxo.capture import is_process_elevated, relaunch_as_admin

    if is_process_elevated():
        return None

    if not already_retried and relaunch_as_admin(extra_args=[ELEVATION_RETRY_FLAG]):
        return 0

    _show_admin_required_notice()
    return 1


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
    rc = ensure_admin_privileges()
    if rc is not None:
        sys.exit(rc)
    from foxo.logger import install_logging, shutdown_logging
    install_logging()
    try:
        from foxo.updater import cleanup_stale_update_dir
        cleanup_stale_update_dir()
    except Exception:
        pass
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
    try:
        exit_code = app.exec()
    finally:
        shutdown_logging()
    if exit_code == RESTART_EXIT_CODE:
        if getattr(sys, 'frozen', False):
            subprocess.Popen([sys.executable] + sys.argv[1:])
        else:
            subprocess.Popen([sys.executable, '-m', 'foxo'] + sys.argv[1:])
        sys.exit(0)
    sys.exit(exit_code)


if __name__ == '__main__':
    main()
