"""Log file for troubleshooting: what the app did, which window was selected, crashes, keyboard layout."""
import atexit
import ctypes
import faulthandler
import locale
import logging
import os
import platform
import sys
import threading
from ctypes import wintypes

log = logging.getLogger("GenshinAutoPlayer")
MAX_LOG_BYTES = 1024 * 1024

_user32 = ctypes.WinDLL("user32")
_kernel32 = ctypes.WinDLL("kernel32")
_user32.GetKeyboardLayoutList.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)]
_user32.GetKeyboardLayoutList.restype = ctypes.c_int
_user32.GetKeyboardLayout.argtypes = [wintypes.DWORD]
_user32.GetKeyboardLayout.restype = ctypes.c_void_p
_user32.GetForegroundWindow.restype = ctypes.c_void_p
_user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]
_user32.GetWindowThreadProcessId.restype = wintypes.DWORD
_kernel32.GetUserDefaultUILanguage.restype = wintypes.WORD
_kernel32.GetUserDefaultLCID.restype = wintypes.DWORD


def get_log_path():
    appdata = os.getenv("APPDATA") or os.path.expanduser("~")
    folder = os.path.join(appdata, "GenshinAutoPlayer")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, "app.log")


def _language_name(langid):
    return locale.windows_locale.get(langid, f"0x{langid:04X}")


def describe_keyboard_layouts():
    """All keyboard layouts installed in Windows, e.g. ['tr_TR (0x041F)', 'en_US (0x0409)']."""
    count = _user32.GetKeyboardLayoutList(0, None)
    handles = (ctypes.c_void_p * count)()
    _user32.GetKeyboardLayoutList(count, handles)
    return [f"{_language_name((h or 0) & 0xFFFF)} (0x{(h or 0) & 0xFFFF:04X})" for h in handles]


def describe_active_layout():
    """Keyboard layout of the window that has focus right now (the game, during playback)."""
    try:
        hwnd = _user32.GetForegroundWindow()
        thread_id = _user32.GetWindowThreadProcessId(hwnd, None) if hwnd else 0
        hkl = _user32.GetKeyboardLayout(thread_id) or 0
        return f"{_language_name(hkl & 0xFFFF)} (hkl 0x{hkl:08X})"
    except Exception as e:
        return f"unknown ({e})"


def log_system_info(app_version, is_admin):
    try:
        log.info("App version: %s | frozen exe: %s", app_version, getattr(sys, "frozen", False))
        log.info("Windows: %s | Python: %s | 64-bit: %s",
                 platform.platform(), platform.python_version(), sys.maxsize > 2 ** 32)
        log.info("Running as administrator: %s", is_admin)
        log.info("Windows display language: %s | regional format: %s",
                 _language_name(_kernel32.GetUserDefaultUILanguage()),
                 _language_name(_kernel32.GetUserDefaultLCID() & 0xFFFF))
        log.info("Installed keyboard layouts: %s", ", ".join(describe_keyboard_layouts()))
        log.info("Active keyboard layout: %s", describe_active_layout())
    except Exception:
        log.exception("Could not collect system info")


def _install_exception_hooks():
    def handle(exc_type, exc, tb):
        log.critical("Unhandled exception", exc_info=(exc_type, exc, tb))
        try:
            sys.__excepthook__(exc_type, exc, tb)
        except Exception:
            pass

    def handle_thread(args):
        name = args.thread.name if args.thread else "?"
        log.critical("Unhandled exception in thread %s", name,
                     exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    sys.excepthook = handle
    threading.excepthook = handle_thread


def setup_logging():
    if log.handlers:
        return get_log_path()
    path = get_log_path()
    try:
        if os.path.exists(path) and os.path.getsize(path) > MAX_LOG_BYTES:
            os.replace(path, path + ".old")
    except OSError:
        pass
    handler = logging.FileHandler(path, mode="a", encoding="utf-8")
    handler.setFormatter(logging.Formatter(
        "%(asctime)s [%(levelname)-7s] %(threadName)s | %(message)s", "%Y-%m-%d %H:%M:%S"))
    log.addHandler(handler)
    log.setLevel(logging.DEBUG)
    log.propagate = False
    try:                                    # hard crashes (native errors) end up in the log too
        faulthandler.enable(file=handler.stream, all_threads=True)  # type: ignore
    except Exception:
        pass
    _install_exception_hooks()
    atexit.register(lambda: log.info("App closed normally"))   # missing line = the app crashed or was killed
    log.info("=" * 60)
    log.info("Session started")
    return path