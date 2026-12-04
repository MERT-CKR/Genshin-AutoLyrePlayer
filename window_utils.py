"""Windows-only helpers: list real top-level windows, fetch their icons, read the foreground window."""
import ctypes
import os
from ctypes import wintypes

from PIL import Image

GAME_TITLES = {"genshin impact", "原神"}
IGNORED_TITLES = {"Program Manager"}

HANDLE = ctypes.c_void_p
user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, HANDLE, wintypes.LPARAM)

user32.EnumWindows.argtypes = [EnumWindowsProc, wintypes.LPARAM]
user32.IsWindowVisible.argtypes = [HANDLE]
user32.GetWindowTextLengthW.argtypes = [HANDLE]
user32.GetWindowTextW.argtypes = [HANDLE, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [HANDLE, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetForegroundWindow.restype = HANDLE
user32.SendMessageTimeoutW.argtypes = [HANDLE, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
                                       wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t
user32.GetDC.argtypes = [HANDLE]
user32.GetDC.restype = HANDLE
user32.ReleaseDC.argtypes = [HANDLE, HANDLE]
user32.FillRect.argtypes = [HANDLE, ctypes.POINTER(wintypes.RECT), HANDLE]
user32.DrawIconEx.argtypes = [HANDLE, ctypes.c_int, ctypes.c_int, HANDLE, ctypes.c_int, ctypes.c_int,
                              wintypes.UINT, HANDLE, wintypes.UINT]
user32.DestroyIcon.argtypes = [HANDLE]
gdi32.CreateCompatibleDC.argtypes = [HANDLE]
gdi32.CreateCompatibleDC.restype = HANDLE
gdi32.CreateDIBSection.argtypes = [HANDLE, ctypes.c_void_p, wintypes.UINT,
                                   ctypes.POINTER(ctypes.c_void_p), HANDLE, wintypes.DWORD]
gdi32.CreateDIBSection.restype = HANDLE
gdi32.SelectObject.argtypes = [HANDLE, HANDLE]
gdi32.SelectObject.restype = HANDLE
gdi32.CreateSolidBrush.argtypes = [wintypes.DWORD]
gdi32.CreateSolidBrush.restype = HANDLE
gdi32.DeleteObject.argtypes = [HANDLE]
gdi32.DeleteDC.argtypes = [HANDLE]
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                ctypes.POINTER(wintypes.DWORD)]
kernel32.CloseHandle.argtypes = [HANDLE]
shell32.ExtractIconExW.argtypes = [wintypes.LPCWSTR, ctypes.c_int, ctypes.POINTER(HANDLE),
                                   ctypes.POINTER(HANDLE), wintypes.UINT]
shell32.ExtractIconExW.restype = wintypes.UINT
dwmapi.DwmGetWindowAttribute.argtypes = [HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD),
                ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
                ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
                ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]


def is_game_window(title):
    return title.strip().lower() in GAME_TITLES


# ---------- basic window info ----------

def _window_title(hwnd):
    length = user32.GetWindowTextLengthW(hwnd)
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value


def _window_pid(hwnd):
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _is_cloaked(hwnd):
    try:
        value = wintypes.DWORD(0)
        dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(value), ctypes.sizeof(value))  # DWMWA_CLOAKED
        return value.value != 0
    except Exception:
        return False


def get_process_path(pid):
    handle = kernel32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(1024)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return buffer.value
        return ""
    finally:
        kernel32.CloseHandle(handle)


def get_foreground_info():
    """(title, exe_name, pid) of the window that has focus right now."""
    try:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return "", "", 0
        pid = _window_pid(hwnd)
        return _window_title(hwnd), os.path.basename(get_process_path(pid)), pid
    except Exception:
        return "", "", 0


def list_open_windows():
    """Visible top-level windows with a title, without this app's own windows.
    Returns [{"title", "hwnd", "pid"}]."""
    own_pid = os.getpid()
    found, seen = [], set()

    def callback(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or _is_cloaked(hwnd):
            return True
        title = _window_title(hwnd).strip()
        if not title or title in seen or title in IGNORED_TITLES:
            return True
        pid = _window_pid(hwnd)
        if pid == own_pid:
            return True
        seen.add(title)
        found.append({"title": title, "hwnd": hwnd, "pid": pid})
        return True

    proc = EnumWindowsProc(callback)
    user32.EnumWindows(proc, 0)
    return found


# ---------- icons ----------

def _icon_from_window(hwnd):
    """Icon the window itself reports (not owned by us, never destroy it)."""
    result = ctypes.c_size_t(0)
    for kind in (1, 2, 0):                                   # big, small2, small
        ok = user32.SendMessageTimeoutW(hwnd, 0x007F, kind, 0, 0x0002, 50, ctypes.byref(result))
        if ok and result.value:
            return result.value
    return 0


def _icon_from_exe(path):
    """First icon of the .exe (owned by us, must be destroyed)."""
    large = HANDLE()
    count = shell32.ExtractIconExW(path, 0, ctypes.byref(large), None, 1)
    return large.value if count and large.value else 0


def _draw_icon(hicon, size, bg_rgb):
    header = BITMAPINFOHEADER()
    header.biSize = ctypes.sizeof(header)
    header.biWidth = size
    header.biHeight = -size                                  # top-down
    header.biPlanes = 1
    header.biBitCount = 32
    screen_dc = user32.GetDC(None)
    memory_dc = gdi32.CreateCompatibleDC(screen_dc)
    bits = ctypes.c_void_p()
    bitmap = gdi32.CreateDIBSection(screen_dc, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
    brush = None
    try:
        if not bitmap or not bits.value:
            return None
        old = gdi32.SelectObject(memory_dc, bitmap)
        red, green, blue = bg_rgb
        brush = gdi32.CreateSolidBrush(red | (green << 8) | (blue << 16))
        user32.FillRect(memory_dc, ctypes.byref(wintypes.RECT(0, 0, size, size)), brush)
        user32.DrawIconEx(memory_dc, 0, 0, hicon, size, size, 0, None, 3)   # DI_NORMAL
        data = ctypes.string_at(bits.value or 0, size * size * 4)
        gdi32.SelectObject(memory_dc, old)
        return Image.frombuffer("RGBA", (size, size), data, "raw", "BGRA", 0, 1).convert("RGB")
    finally:
        if brush:
            gdi32.DeleteObject(brush)
        if bitmap:
            gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memory_dc)
        user32.ReleaseDC(None, screen_dc)


def get_window_icon(window, size=32, bg_rgb=(255, 255, 255)):
    """PIL image of the window's icon drawn on a solid background, or None."""
    try:
        owned = False
        hicon = _icon_from_window(window["hwnd"])
        if not hicon:
            path = get_process_path(window["pid"])
            if path:
                hicon = _icon_from_exe(path)
                owned = True
        if not hicon:
            return None
        try:
            return _draw_icon(hicon, size, bg_rgb)
        finally:
            if owned:
                user32.DestroyIcon(hicon)
    except Exception:
        return None