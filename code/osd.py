"""调试用 OSD 叠加层。

全屏、透明、置顶、鼠标穿透，直接叠在游戏画面上框出识别区域。
所有模块（main / vision / actions / osd_tester）共用本模块，不依赖任何具体模板。
"""

import ctypes
import os
import threading
import time

# 叠加层配色，同一个标签始终取同一个颜色
PALETTE = [
    "#00ff00", "#00aaff", "#ffcc00", "#ff00ff", "#00ffff", "#ff8800",
    "#ffff00", "#66ff99", "#ff5555", "#aa88ff", "#88ffcc", "#ffaacc",
]

# 会被 Windows 当成透明色抠掉的画布底色
TRANSPARENT_COLOR = "#010203"


def enable_dpi_awareness():
    """截图和叠加层都改用物理像素坐标，高分屏缩放时才不会错位"""
    if os.name != "nt":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def esc_pressed():
    """读取 ESC 的物理按键状态，无需窗口焦点，避免抢走游戏输入"""
    if os.name != "nt":
        return False
    return bool(ctypes.windll.user32.GetAsyncKeyState(0x1B) & 0x8000)


def mouse_buttons():
    """当前鼠标左右键是否按下（物理状态，不需要窗口焦点）。

    返回 (left, right)。叠加层是鼠标穿透的，这里只读取按键状态，
    不会拦截点击 —— 点击仍会传给下面的游戏窗口。
    """
    if os.name != "nt":
        return False, False
    user32 = ctypes.windll.user32
    left = bool(user32.GetAsyncKeyState(0x01) & 0x8000)
    right = bool(user32.GetAsyncKeyState(0x02) & 0x8000)
    return left, right


def label_color(label):
    """按标签内容固定选色，同一模板每次颜色一致"""
    if not label:
        return PALETTE[0]
    return PALETTE[sum(label.encode("utf-8")) % len(PALETTE)]


class OSDOverlay:
    """全屏透明、置顶、鼠标穿透的叠加层；所有方法都必须在创建它的线程里调用"""

    def __init__(self):
        import tkinter as tk

        import pyautogui

        self.root = tk.Tk()
        self.root.overrideredirect(True)  # 去掉标题栏和边框
        self.root.attributes("-topmost", True)
        self.root.attributes("-transparentcolor", TRANSPARENT_COLOR)
        width, height = pyautogui.size()
        self.root.geometry(f"{width}x{height}+0+0")
        self.canvas = tk.Canvas(
            self.root,
            bg=TRANSPARENT_COLOR,
            highlightthickness=0,
            borderwidth=0,
        )
        self.canvas.pack(fill="both", expand=True)
        self.root.update_idletasks()
        self.offset = (0, 0)   # 绘制偏移：截图只截窗口时用它把相对坐标对到屏幕
        self._hwnd = 0
        if os.name == "nt":
            self._hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            self._make_click_through()
        # 让叠加层不出现在截图里，否则截图会把调试框当成游戏画面
        self.capture_excluded = self._exclude_from_capture()

    def _make_click_through(self):
        """加上 WS_EX_TRANSPARENT，让鼠标点击和焦点穿透到下面的游戏窗口"""
        GWL_EXSTYLE = -20
        WS_EX_LAYERED = 0x00080000
        WS_EX_TRANSPARENT = 0x00000020
        WS_EX_TOOLWINDOW = 0x00000080
        WS_EX_NOACTIVATE = 0x08000000

        user32 = ctypes.windll.user32
        style = user32.GetWindowLongW(self._hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(
            self._hwnd,
            GWL_EXSTYLE,
            style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
        )

    def _exclude_from_capture(self):
        """WDA_EXCLUDEFROMCAPTURE（Win10 2004+）：窗口对人可见，但不进入截图"""
        WDA_EXCLUDEFROMCAPTURE = 0x00000011
        if not self._hwnd:
            return False
        try:
            return bool(ctypes.windll.user32.SetWindowDisplayAffinity(self._hwnd, WDA_EXCLUDEFROMCAPTURE))
        except Exception:
            return False

    def clear(self):
        self.canvas.delete("all")

    # 绘制偏移：截图只截窗口时，识别结果是窗口内相对坐标，
    # 画到全屏叠加层上要加上窗口左上角的位置。
    def set_offset(self, dx, dy):
        self.offset = (int(dx), int(dy))

    def get_offset(self):
        return self.offset

    def _off(self, x, y):
        return x + self.offset[0], y + self.offset[1]

    # 在 (x, y) 处以宽 w 高 h 画框，可选标签文字
    def draw_box(self, x, y, w, h, label=None, color="#00ff00", width=2):
        c = self.canvas
        x, y = self._off(x, y)
        c.create_rectangle(x, y, x + w, y + h, outline=color, width=width)
        tick = max(4, min(w, h) // 4)  # 四角加粗，复杂画面上更容易定位
        for x1, y1, x2, y2 in (
            (x, y, x + tick, y), (x, y, x, y + tick),
            (x + w, y, x + w - tick, y), (x + w, y, x + w, y + tick),
            (x, y + h, x + tick, y + h), (x, y + h, x, y + h - tick),
            (x + w, y + h, x + w - tick, y + h), (x + w, y + h, x + w, y + h - tick),
        ):
            c.create_line(x1, y1, x2, y2, fill=color, width=width + 1)
        if label:
            text_y = y - 8 if y >= 16 else y + 10
            c.create_text(x + 2, text_y, text=label, fill=color, anchor="w",
                          font=("Consolas", 10, "bold"))

    # 在两个点之间画一条线（用来标 10x1 的取色采样线）
    def draw_line(self, x1, y1, x2, y2, label=None, color="#00ff00", width=1):
        c = self.canvas
        x1, y1 = self._off(x1, y1)
        x2, y2 = self._off(x2, y2)
        c.create_line(x1, y1, x2, y2, fill=color, width=width)
        if label:
            c.create_text(x2 + 4, y1 - 8, text=label, fill=color, anchor="w",
                          font=("Consolas", 9, "bold"))

    # 在 (x, y) 画一个小标记点，旁边写名称（比十字准星整洁，适合密集标注）
    def draw_marker(self, x, y, label=None, color="#ff00ff", size=3):
        c = self.canvas
        x, y = self._off(x, y)
        c.create_rectangle(x - size, y - size, x + size, y + size,
                           fill=color, outline=color)
        if label:
            c.create_text(x + size + 4, y - 7, text=label, fill=color, anchor="w",
                          font=("Consolas", 9, "bold"))

    # 与 draw_* 等价的短名，供调参脚本直接调用
    def box(self, x, y, w, h, label=None, color=None, width=2):
        self.draw_box(x, y, w, h, label, color or "#00ff00", width)

    def line(self, x1, y1, x2, y2, label=None, color=None, width=1):
        self.draw_line(x1, y1, x2, y2, label, color or "#00ff00", width)

    def marker(self, x, y, label=None, color=None, size=3):
        self.draw_marker(x, y, label, color or "#ff00ff", size)

    # 在 (x, y) 打一个十字准星
    def mark_point(self, x, y, label=None, color="#ff00ff", radius=10):
        c = self.canvas
        x, y = self._off(x, y)
        c.create_line(x - radius - 6, y, x + radius + 6, y, fill=color, width=1)
        c.create_line(x, y - radius - 6, x, y + radius + 6, fill=color, width=1)
        c.create_oval(x - radius, y - radius, x + radius, y + radius, outline=color, width=1)
        if label:
            c.create_text(x + radius + 10, y - 10, text=label, fill=color, anchor="w",
                          font=("Consolas", 9, "bold"))

    # 信息面板（黑底不透明，保证在亮色画面上也看得清）
    def draw_hud(self, text, color="#00ff00", origin=(8, 8)):
        if not text:
            return
        c = self.canvas
        lines = text.split("\n")
        box_w = max(len(line) for line in lines) * 12 + 20
        box_h = len(lines) * 24 + 12
        x, y = self._off(*origin)
        c.create_rectangle(x, y, x + box_w, y + box_h,
                           fill="#000000", outline=color, width=1)
        c.create_text(x + 8, y + 8, text=text, fill=color, anchor="nw",
                      justify="left", font=("Consolas", 10, "bold"))

    def refresh(self):
        self.root.update()

    def hide(self):
        self.root.withdraw()

    def show(self):
        self.root.deiconify()
        self.root.attributes("-topmost", True)

    def close(self):
        try:
            self.root.destroy()
        except Exception:
            pass


class DebugOSD:
    """后台线程持续重绘的叠加层。

    自动挂机是阻塞执行的（中间还夹着 sleep），没法在主循环里驱动重绘，
    所以把窗口交给独立线程：检测代码只要调用 box()/point()/set_hud() 投递结果，
    框会在屏幕上保留 hold_seconds 秒后自动消失。
    """

    def __init__(self, hold_seconds=3.0, refresh_interval=0.1):
        self.hold_seconds = hold_seconds
        self.refresh_interval = refresh_interval
        self.capture_excluded = False
        self.error = None
        self._lock = threading.Lock()
        self._items = []
        self._hud_text = ""
        self._offset = (0, 0)
        self._applied_offset = (0, 0)
        self._want_visible = True
        self._applied_visible = True
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, name="DebugOSD", daemon=True)

    # ------------------------------------------------------------ 生命周期
    def start(self, timeout=3.0):
        self._thread.start()
        self._ready.wait(timeout)
        return self.is_alive()

    def is_alive(self):
        return self.error is None and self._thread.is_alive()

    def stop(self, timeout=1.5):
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout)

    # ------------------------------------------------------------ 投递内容
    def box(self, x, y, w, h, label=None, hold=None, color=None):
        self._push("box", (int(x), int(y), int(w), int(h)), label, hold, color)

    def line(self, x1, y1, x2, y2, label=None, hold=None, color=None, width=1):
        self._push("line", (int(x1), int(y1), int(x2), int(y2), int(width)),
                   label, hold, color)

    def point(self, x, y, label=None, hold=None, color=None):
        self._push("point", (int(x), int(y)), label, hold, color)

    def marker(self, x, y, label=None, hold=None, color=None, size=3):
        self._push("marker", (int(x), int(y), int(size)), label, hold, color)

    def _push(self, kind, coords, label, hold, color=None):
        if self._stop.is_set():
            return
        expire = time.time() + (self.hold_seconds if hold is None else hold)
        with self._lock:
            self._items.append({
                "kind": kind,
                "coords": coords,
                "label": label,
                "color": color or label_color(label),
                "expire": expire,
            })

    def set_hud(self, text):
        with self._lock:
            self._hud_text = text or ""

    def set_offset(self, dx, dy):
        """告诉叠加层：识别坐标以 (dx, dy) 为原点（窗口裁剪时的窗口左上角）。

        Tk 只能在绘制线程里操作，所以这里只记下目标值，
        由 _run() 在下一帧真正应用到 OSDOverlay 上。
        """
        with self._lock:
            self._offset = (int(dx), int(dy))

    def get_offset(self):
        with self._lock:
            return self._offset

    def clear(self):
        with self._lock:
            self._items.clear()

    # ------------------------------------------------------------ 截图配合
    def begin_capture(self, timeout=0.4):
        """截图前调用；叠加层无法从截图中排除时临时隐藏它"""
        if self.capture_excluded:
            return
        with self._lock:
            self._want_visible = False
        self._wait_applied(False, timeout)

    def end_capture(self):
        if self.capture_excluded:
            return
        with self._lock:
            self._want_visible = True
        self._wait_applied(True, 0.4)

    def _wait_applied(self, visible, timeout):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self._applied_visible == visible:
                return
            time.sleep(0.01)

    # ------------------------------------------------------------ 绘制线程
    def _run(self):
        overlay = None
        try:
            overlay = OSDOverlay()
            self.capture_excluded = overlay.capture_excluded
        except Exception as exc:  # 叠加层不可用就让主程序照常运行
            self.error = exc
            self._ready.set()
            return
        self._ready.set()
        try:
            while not self._stop.is_set():
                with self._lock:
                    now = time.time()
                    self._items = [it for it in self._items if it["expire"] > now]
                    items = list(self._items)
                    hud = self._hud_text
                    want_visible = self._want_visible
                    offset = self._offset

                if offset != self._applied_offset:
                    overlay.set_offset(*offset)
                    self._applied_offset = offset

                if want_visible != self._applied_visible:
                    if want_visible:
                        overlay.show()
                    else:
                        overlay.hide()
                    self._applied_visible = want_visible

                if want_visible:
                    overlay.clear()
                    for it in items:
                        if it["kind"] == "box":
                            overlay.draw_box(*it["coords"], it["label"], it["color"])
                        elif it["kind"] == "line":
                            *pts, width = it["coords"]
                            overlay.draw_line(*pts, it["label"], it["color"], width)
                        elif it["kind"] == "marker":
                            *pt, size = it["coords"]
                            overlay.draw_marker(*pt, it["label"], it["color"], size)
                        else:
                            overlay.mark_point(*it["coords"], it["label"], it["color"])
                    overlay.draw_hud(hud)
                    overlay.refresh()

                self._stop.wait(self.refresh_interval)
        except Exception as exc:
            self.error = exc
        finally:
            overlay.close()

# ============================================================================
# 模块级"当前叠加层"接口
#
# vision / actions 不应该各自维护一个 _osd 全局（那会变成三份状态）。
# 主程序调用 set_current() 挂上叠加层，之后其它模块直接用这里的 osd_* 函数；
# 没有挂载时所有调用都是空操作，关掉 OSD 不需要改任何调用点。
# ============================================================================
_CURRENT = None


def set_current(overlay):
    """挂上（或传 None 摘掉）当前正在使用的叠加层。"""
    global _CURRENT
    _CURRENT = overlay
    return _CURRENT


def get_current():
    return _CURRENT


def osd_box(x, y, w, h, label=None, color=None):
    if _CURRENT is not None:
        _CURRENT.box(x, y, w, h, label, color=color)


def osd_line(x1, y1, x2, y2, label=None, color=None, width=2):
    if _CURRENT is not None:
        _CURRENT.line(x1, y1, x2, y2, label, color=color, width=width)


def osd_point(x, y, label=None, color=None):
    if _CURRENT is not None:
        _CURRENT.point(x, y, label, color=color)


def osd_marker(x, y, label=None, color=None, size=3):
    """Small labelled dot - cleaner than a crosshair when many are drawn."""
    if _CURRENT is not None:
        _CURRENT.marker(x, y, label, color=color, size=size)


def osd_hud(text):
    if _CURRENT is not None:
        _CURRENT.set_hud(text)


def osd_clear():
    if _CURRENT is not None:
        _CURRENT.clear()


def osd_capture_begin():
    """截图前调用：叠加层无法从截图中排除时先临时隐藏它。"""
    if _CURRENT is not None:
        _CURRENT.begin_capture()


def osd_set_offset(dx, dy):
    """告诉叠加层：识别坐标是以 (dx, dy) 为原点的窗口相对坐标。"""
    if _CURRENT is not None:
        _CURRENT.set_offset(dx, dy)


def osd_capture_end():
    if _CURRENT is not None:
        _CURRENT.end_capture()
