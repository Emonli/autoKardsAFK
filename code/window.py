"""window.py - 用 ctypes 找游戏窗口，拿到客户区的屏幕坐标。

为什么用 ctypes 而不是 pygetwindow：
  * 只用 stdlib，不需要额外依赖或管理员权限；
  * GetClientRect + ClientToScreen 给的是**客户区**（不含标题栏/边框），
    模板坐标才和游戏内部坐标一致；pygetwindow 给的是含边框的窗口矩形。

不读取游戏内存、不注入，只查询窗口几何信息。
"""

import ctypes
import os
from ctypes import wintypes

IS_WINDOWS = os.name == "nt"


class _RECT(ctypes.Structure):
    _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                ("right", wintypes.LONG), ("bottom", wintypes.LONG)]


class _POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


def _user32():
    return ctypes.windll.user32


def list_windows():
    """所有可见顶层窗口 [(hwnd, title), ...]，调试用。"""
    if not IS_WINDOWS:
        return []
    user32 = _user32()
    found = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _callback(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                if buf.value.strip():
                    found.append((hwnd, buf.value))
        return True

    try:
        user32.EnumWindows(WNDENUMPROC(_callback), 0)
    except Exception:
        return []
    return found


def find_window(title_part="kards", allow_contains=False):
    """按标题找游戏窗口，返回 (hwnd, title) 或 None。

    匹配优先级：完全一致 -> 以它开头 -> （可选）包含它。
    默认不允许"包含"匹配：那样 "kards" 会命中
    "osd_tester.py - autoKardsAFK - Visual Studio Code" 这类无关窗口。

    同一优先级下若有多个候选（例如上次崩溃残留的同名窗口），
    取**客户区最大**的那个 —— 游戏窗口通常比残留窗口大。
    """
    if not IS_WINDOWS:
        return None

    needle = title_part.strip().lower()
    if not needle:
        return None

    candidates = list_windows()
    for tier in ("exact", "startswith", "contains"):
        if tier == "contains" and not allow_contains:
            break
        matches = []
        for hwnd, title in candidates:
            shown = title.strip().lower()
            hit = ((tier == "exact" and shown == needle)
                   or (tier == "startswith" and shown.startswith(needle))
                   or (tier == "contains" and needle in shown))
            if hit:
                matches.append((hwnd, title))
        if not matches:
            continue
        if len(matches) == 1:
            return matches[0]
        # Several windows share the title: prefer the one with the largest
        # usable client area (stale windows are usually tiny or minimised).
        best = None
        for hwnd, title in matches:
            rect = client_rect(hwnd)
            area = rect[2] * rect[3] if rect else -1
            if best is None or area > best[0]:
                best = (area, hwnd, title)
        if best is not None and best[0] > 0:
            return best[1], best[2]
        return matches[0]
    return None


def client_rect(hwnd):
    """客户区在屏幕上的位置，返回 (x, y, w, h)；失败/最小化返回 None。"""
    if not IS_WINDOWS or not hwnd:
        return None

    user32 = _user32()
    try:
        if user32.IsIconic(hwnd):     # 最小化：几何信息不可信
            return None
        rc = _RECT()
        if not user32.GetClientRect(hwnd, ctypes.byref(rc)):
            return None
        width = int(rc.right - rc.left)
        height = int(rc.bottom - rc.top)
        if width <= 0 or height <= 0:
            return None
        pt = _POINT(0, 0)
        if not user32.ClientToScreen(hwnd, ctypes.byref(pt)):
            return None
        return int(pt.x), int(pt.y), width, height
    except Exception:
        return None


def find_client_rect(title_part="kards"):
    """找窗口并返回客户区 (x, y, w, h)；找不到返回 None。"""
    found = find_window(title_part)
    if not found:
        return None
    return client_rect(found[0])


def describe(title_part="kards"):
    """一行诊断文本，方便打印到日志。"""
    found = find_window(title_part)
    if not found:
        return f'window "{title_part}" not found'
    hwnd, title = found
    rect = client_rect(hwnd)
    if rect is None:
        return f'window "{title}" found but has no usable client rect'
    return f'window "{title}" client rect = {rect}'
