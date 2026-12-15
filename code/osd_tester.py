"""osd_tester.py - 识别调参台：把 vision 的结果实时叠在游戏画面上。

直接在 IDE 里按运行即可（用 main 环境解释器），要显示什么改下面的开关。

命令行（可选，会覆盖开关）：
    python code/osd_tester.py --once        # 只检测一次并打印
    python code/osd_tester.py --actionable  # 只看单位
    python code/osd_tester.py --hand        # 只看手牌
    python code/osd_tester.py --templates   # 全模板命中矩阵

ESC 退出。改了 config.py 里的阈值后直接跑这个看效果，不用走完整局流程。
"""

import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
import pyautogui

import config
import vision
import window
from osd import (OSDOverlay, PALETTE, enable_dpi_awareness, esc_pressed,
                 mouse_buttons, osd_capture_begin, osd_capture_end)

enable_dpi_awareness()

# ================================================================ 显示开关
# 直接改这里的 True/False，然后重新运行本文件（不需要命令行参数）。
SHOW_UNITS = True          # 场上单位：兵种框 + 锚点/偏移/采样线/抓取点/Avail.
SHOW_HAND = False          # 手牌：K 标记 + 取色判定线
SHOW_LEGEND = True         # 左上角参数卡（当前所有 offset 的值）
SHOW_SCORE_PANEL = False    # 一个单位都没匹配到时，显示各模板的最高分
SHOW_TEMPLATES = False     # 额外画出所有模板命中框（很吵，排查素材时才开）

# 采样线与标记点：关掉后只看结论框
SHOW_MARKERS = True        # anchor / offset / grab 三个小方点
SHOW_PROBE_LINE = True     # 10x1 取色线
SHOW_LINE_HITS = True      # 在采样线右侧标注 w10 hitsN

# ================================================================ 光标与量距工具
SHOW_CURSOR_INFO = True    # 显示鼠标位置与该处像素颜色（窗口相对坐标）
SHOW_CURSOR_MARK = True    # 在鼠标位置画一个准星

# 量距工具：左键第一次设锚点，之后每次左键加一个参考点，右键清空。
# 注意：叠加层是鼠标穿透的，点击同时也会传给下面的游戏窗口。
ENABLE_ANCHOR_TOOL = True
ANCHOR_COLOR = "#ffcc00"           # 锚点
REF_COLOR = "#00ffff"              # 参考点
MEASURE_COLOR = "#ff66cc"          # 锚点到参考点的连线

# ================================================================ 窗口裁剪
# True  = 只截游戏窗口的客户区，识别和绘制都以窗口左上角为原点（更快、误匹配更少）
# False = 全屏截图（原来的行为）
CAPTURE_WINDOW_ONLY = True
WINDOW_TITLE = "kards"     # 标题子串，大小写不敏感
SHOW_WINDOW_BOX = True     # 在窗口客户区外沿画一圈边框，确认裁到位了

# 最近一次截图对应的窗口客户区 (x, y, w, h)；全屏模式为 (0, 0, 屏宽, 屏高)
LAST_REGION = (0, 0, 0, 0)

# 调试用模板表：(标签, 图片路径, 阈值, 是否多目标, 去重距离)
# 阈值与 config.py 中实际使用的值保持一致，方便对照排查
TEMPLATES = [
    ("continue", config.continue_image_path, 0.8, False, 30),
    ("start", config.start_image_path, 0.8, False, 30),
    ("confirm", config.confirm_image_path, 0.8, False, 30),
    ("endturn", config.endturn_image_path, config.ENDTURN_THRESHOLD, False, 30),
    ("endturn2", config.endturn2_image_path, config.ENDTURN_THRESHOLD, False, 30),
    ("setting", config.setting_image_path, 0.7, False, 30),
    ("surrender", config.surrender_image_path, 0.8, False, 30),
    ("No", config.No_image_path, 0.8, False, 30),
    ("chat", config.chat_image_path, 0.8, False, 30),
    ("defeated", config.defeated_image_path, 0.8, False, 30),
    ("victory", config.victory_image_path, 0.8, False, 30),
    ("receive", config.receive_image_path, 0.8, False, 30),
    ("decline", config.decline_image_path, 0.8, False, 30),
    ("HQ", config.HQ_image_path, config.HQ_THRESHOLD, True, config.HQ_MIN_DIST),
    ("guard", config.guard_image_path, config.GUARD_THRESHOLD, True, config.GUARD_MIN_DIST),
    ("be_guard", config.be_guard_image_path, config.BE_GUARD_THRESHOLD, True, config.BE_GUARD_MIN_DIST),
    ("be_guard_2", config.be_guard2_image_path, config.BE_GUARD_THRESHOLD, True, config.BE_GUARD_MIN_DIST),
    ("veteran", config.veteran_image_path, config.VETERAN_THRESHOLD, True, config.VETERAN_MIN_DIST),
]
# 兵种模板（场上单位）与 K 字形（手牌）由 config 统一给出，这里不重复抄
TEMPLATES += [(f"unit:{name}", path, threshold, True, config.UNIT_SAME_TYPE_MIN_DIST)
              for name, path, threshold in config.UNIT_TYPES]
TEMPLATES += [(f"k:{os.path.splitext(os.path.basename(path))[0]}", path, threshold,
               True, config.UNIT_SAME_TYPE_MIN_DIST)
              for path, threshold in config.K_VARIANTS]

MAX_BOXES_PER_TEMPLATE = 40   # 防止 8x11 的小模板刷出上百个误匹配
MATCH_WORKERS = 8             # cv2.matchTemplate 会释放 GIL，多线程能明显缩短单帧耗时


def take_screenshot(region=None):
    osd_capture_begin()
    try:
        shot = pyautogui.screenshot(region=region)
    finally:
        osd_capture_end()
    return cv2.cvtColor(np.array(shot), cv2.COLOR_RGB2BGR)


def capture_frame(overlay=None):
    """截一帧用于识别，并把坐标系固定下来。

    CAPTURE_WINDOW_ONLY 打开时只截游戏窗口客户区：
      * 返回的帧以窗口左上角为 (0, 0)；
      * overlay 的绘制偏移设为窗口在屏幕上的位置，所有标注自动对齐；
      * 全屏模式下偏移是 (0, 0)，行为与以前完全一致。
    找不到窗口时自动退回全屏，不会中断调试。
    """
    global LAST_REGION

    region = None
    if CAPTURE_WINDOW_ONLY:
        rect = window.find_client_rect(WINDOW_TITLE)
        if rect is not None:
            region = rect
        else:
            if not capture_frame.warned:
                print(f"[tester] {window.describe(WINDOW_TITLE)} -> fallback to full screen")
                capture_frame.warned = True

    if overlay is None or overlay.capture_excluded:
        frame = take_screenshot(region)
    else:
        overlay.hide()                       # 叠加层会进截图时先藏起来
        frame = take_screenshot(region)
        overlay.show()

    if region is None:
        region = (0, 0, frame.shape[1], frame.shape[0])
    LAST_REGION = region
    if overlay is not None:
        overlay.set_offset(region[0], region[1])
    return frame


capture_frame.warned = False


def reset_region_warning():
    capture_frame.warned = False


def report_capture_mode():
    """启动时打印一次：截的是窗口还是全屏、窗口多大。"""
    if not CAPTURE_WINDOW_ONLY:
        print("[tester] capture = full screen")
        return
    found = window.find_window(WINDOW_TITLE)
    if not found:
        print(f'[tester] capture = window "{WINDOW_TITLE}" -> NOT FOUND, '
              f'will fall back to full screen')
        print(f'[tester]   run `python code/osd_tester.py --windows` to list titles')
        return
    hwnd, title = found
    rect = window.client_rect(hwnd)
    if rect is None:
        print(f'[tester] capture = window "{title}" -> no usable client rect '
              f'(minimised?), will fall back to full screen')
        return
    print(f'[tester] capture = window "{title}" client {rect[2]}x{rect[3]} '
          f'at ({rect[0]},{rect[1]})')
    print(f"[tester]   all coordinates below are window-relative")


def local_mouse(frame):
    """鼠标在帧内的相对坐标（帧是窗口客户区时已扣掉窗口偏移）。"""
    mx, my = pyautogui.position()
    if frame is not None:
        mx -= LAST_REGION[0]
        my -= LAST_REGION[1]
    return mx, my


def in_frame(frame, x, y):
    return (frame is not None
            and 0 <= y < frame.shape[0] and 0 <= x < frame.shape[1])


def draw_window_box(overlay):
    """在窗口客户区外沿画一圈框（坐标是窗口相对的，偏移由 OSD 负责）。"""
    if not SHOW_WINDOW_BOX or not CAPTURE_WINDOW_ONLY:
        return None
    x, y, w, h = LAST_REGION
    if w <= 0 or h <= 0 or (x == 0 and y == 0 and w == 0):
        return None
    overlay.draw_box(0, 0, max(1, w - 1), max(1, h - 1),
                     f"window {w}x{h}", "#ff66cc", width=2)
    return LAST_REGION


# ---------------------------------------------------------------- 光标取色
def cursor_sample(frame, x, y):
    """返回鼠标处的 BGR 与 HSV；越界返回 None。"""
    if not in_frame(frame, x, y):
        return None
    bgr = frame[y, x]
    hsv = cv2.cvtColor(np.uint8([[bgr]]), cv2.COLOR_BGR2HSV)[0][0]
    return (tuple(int(v) for v in bgr), tuple(int(v) for v in hsv))


def draw_cursor(overlay, frame):
    """显示鼠标位置、该处 BGR/HSV，并在鼠标处画准星。"""
    if not SHOW_CURSOR_INFO and not SHOW_CURSOR_MARK:
        return None
    mx, my = local_mouse(frame)
    sample = cursor_sample(frame, mx, my)
    if SHOW_CURSOR_MARK and in_frame(frame, mx, my):
        overlay.mark_point(mx, my, color="#ffffff")
    return sample


def hud_cursor(mx, my, sample):
    if sample is None:
        return f"cursor ({mx},{my})  outside window"
    bgr, hsv = sample
    return (f"cursor ({mx},{my})  "
            f"BGR{bgr}  HSV{hsv}")


# ---------------------------------------------------------------- 量距工具
class AnchorTool:
    """左键设锚点/加参考点，右键清空。

    按键用 GetAsyncKeyState 在渲染循环里轮询（每帧约 0.5~0.7 秒）。
    因此**快速点击可能被漏掉** —— 请按住 0.5 秒以上再松开。
    这是刻意的取舍：改成后台高频采集会把事件排队，反而要等下一轮
    识别结束才响应，感觉更"卡"。

    叠加层是鼠标穿透的，点击同时会传给游戏窗口，调试时注意别点在会
    触发游戏动作的位置。
    """

    def __init__(self):
        self.anchor = None          # (x, y) 窗口相对坐标
        self.references = []        # [(x, y), ...]
        self._left_down = False
        self._right_down = False

    def update(self, frame):
        """轮询一次按键，处理边沿触发。返回 True 表示状态有变化。"""
        if not ENABLE_ANCHOR_TOOL:
            return False
        left, right = mouse_buttons()
        changed = False

        if right and not self._right_down:
            if self.anchor is not None or self.references:
                print("[anchor] cleared")
            self.anchor = None
            self.references.clear()
            changed = True
        self._right_down = right

        if left and not self._left_down:
            mx, my = local_mouse(frame)
            if in_frame(frame, mx, my):
                if self.anchor is None:
                    self.anchor = (mx, my)
                    print(f"[anchor] set anchor at ({mx},{my})")
                else:
                    self.references.append((mx, my))
                    dx = mx - self.anchor[0]
                    dy = my - self.anchor[1]
                    print(f"[anchor] reference ({mx},{my})  "
                          f"offset from anchor ({dx:+d},{dy:+d})")
                changed = True
        self._left_down = left
        return changed

    def clear(self):
        self.anchor = None
        self.references.clear()

    def draw(self, overlay):
        """画锚点、参考点、连线与相对偏移标签。"""
        if not ENABLE_ANCHOR_TOOL or self.anchor is None:
            return
        ax, ay = self.anchor
        # 先画连线，再画点 —— 否则线段会盖住锚点中心，看不出锚点在哪。
        for rx, ry in self.references:
            overlay.draw_line(ax, ay, rx, ry, color=MEASURE_COLOR, width=1)
        overlay.marker(ax, ay, "ANCHOR", color=ANCHOR_COLOR, size=4)
        for index, (rx, ry) in enumerate(self.references, 1):
            dx, dy = rx - ax, ry - ay
            overlay.marker(rx, ry, f"#{index} ({dx:+d},{dy:+d})",
                           color=REF_COLOR, size=3)

    def hud_text(self):
        if not ENABLE_ANCHOR_TOOL:
            return "anchor tool: off"
        if self.anchor is None:
            return "left click = set anchor    right click = clear"
        lines = [f"anchor {self.anchor}   refs {len(self.references)}"]
        for index, (rx, ry) in enumerate(self.references, 1):
            lines.append(f"  #{index} ({rx},{ry})  "
                         f"offset ({rx - self.anchor[0]:+d},"
                         f"{ry - self.anchor[1]:+d})")
        return "\n".join(lines)


ANCHOR_TOOL = AnchorTool()


def build_template_table():
    """预加载模板，避免每帧重复读盘。"""
    table = []
    for index, (label, path, threshold, multi, min_dist) in enumerate(TEMPLATES):
        if not os.path.exists(path):
            print(f"[warn] template missing: {path}")
            continue
        template = cv2.imread(path, cv2.IMREAD_COLOR)
        if template is None:
            print(f"[warn] cannot read template: {path}")
            continue
        table.append({
            "label": label,
            "template": template,
            "threshold": threshold,
            "multi": multi,
            "min_dist": min_dist,
            "color": PALETTE[index % len(PALETTE)],
        })
    return table


def match_item(screenshot, item):
    """Match one template against the frame; returns (item, boxes)."""
    if item["multi"]:
        boxes = vision.find_all_matches(
            screenshot, item["template"], item["threshold"],
            item["min_dist"], limit=MAX_BOXES_PER_TEMPLATE,
        )
    else:
        best = vision.find_best_match(screenshot, item["template"], item["threshold"])
        boxes = [best] if best else []
    return item, boxes


def debug_single(image_path, threshold=0.8):
    """Check a single template and print the result (quick asset sanity check)."""
    template = cv2.imread(image_path, cv2.IMREAD_COLOR)
    match = vision.find_best_match(take_screenshot(), template, threshold)
    if match is None:
        print(f"[tester] {image_path}: no match (threshold {threshold})")
    else:
        x, y, w, h, score = match
        print(f"[tester] {image_path}: hit ({x}, {y}) {w}x{h} score={score:.3f}")
    return match


# ---------------------------------------------------------------- 模式一：全部模板
def draw_templates(overlay, results):
    matched = 0
    for item, boxes in results:
        for x, y, w, h, score in boxes:
            overlay.draw_box(x, y, w, h, f"{item['label']} {score:.2f}", item["color"])
            matched += 1
    return matched


def hud_templates(matched, total, frame_time, started):
    return "\n".join([
        f"osd_tester  templates    ESC to quit    {frame_time:.2f}s/frame",
        f"hits {matched}/{total}    running {time.time() - started:.0f}s",
        f"region={LAST_REGION}",
    ])


def run_templates(overlay, interval, max_seconds):
    templates = build_template_table()
    print(f"[tester] template mode: {len(templates)} template(s); press ESC to quit")
    started = time.time()
    pool = ThreadPoolExecutor(max_workers=MATCH_WORKERS)
    try:
        while True:
            if esc_pressed():
                break
            if max_seconds is not None and time.time() - started >= max_seconds:
                break
            frame_started = time.time()

            screenshot = capture_frame(overlay)

            results = list(pool.map(lambda item: match_item(screenshot, item), templates))
            overlay.clear()
            draw_window_box(overlay)
            matched = draw_templates(overlay, results)
            mouse = local_mouse(screenshot)
            sample = cursor_sample(screenshot, mouse[0], mouse[1])
            overlay.draw_hud(hud_templates(matched, len(templates),
                                           time.time() - frame_started, started)
                             + "\n" + hud_cursor(mouse[0], mouse[1], sample))
            ANCHOR_TOOL.update(screenshot)
            ANCHOR_TOOL.draw(overlay)
            if in_frame(screenshot, mouse[0], mouse[1]):
                overlay.mark_point(mouse[0], mouse[1], color="#ffffff")
            overlay.refresh()
            time.sleep(max(0.0, interval - (time.time() - frame_started)))
    finally:
        pool.shutdown(wait=False)


# ---------------------------------------------------------------- 模式二：能否行动
def draw_actionable(overlay, units, clear=True):
    """Annotate every offset and decision so parameters can be tuned by eye.

    Drawn per unit:
      - box           : the matched type icon (label = unit type)
      - yellow marker : anchor (icon top-left) - where all offsets start
      - orange marker : offset point (anchor moved by SCAN_OFFSET_X/-Y)
      - green/red line: the 1px colour probe strip
      - magenta dot   : drag grab point (UNIT_GRAB_X/Y)
      - Avail. label  : decision
    """
    if clear:
        overlay.clear()
    available = 0
    for u in units:
        ax, ay = u["anchor"]
        sx0, sy, sx1, _ = u["scan_line"]
        ok = u["available"]

        # 1) decision box (behind everything else)
        overlay.draw_box(u["x"], u["y"], u["w"], u["h"],
                         f"{u['type']} Avail." if ok else u["type"],
                         color=config.OSD_COLOR_AVAILABLE if ok else config.OSD_COLOR_SCAN,
                         width=2 if ok else 1)
        # 2) probe strip
        if SHOW_PROBE_LINE:
            overlay.draw_line(sx0, sy, sx1, sy,
                              color=config.OSD_COLOR_OK if ok else config.OSD_COLOR_FAIL,
                              width=3 if ok else 1,
                              label=(f"w{config.SCAN_WIDTH} hits{u['count']}"
                                     if SHOW_LINE_HITS else None))
        # 3) markers last so they stay visible on top of the boxes
        if SHOW_MARKERS:
            overlay.marker(ax, ay, "anchor", color=config.OSD_COLOR_ANCHOR, size=3)
            overlay.marker(sx0, sy, f"X{config.SCAN_OFFSET_X} Y-{config.SCAN_OFFSET_Y}",
                           color=config.OSD_COLOR_HIT, size=2)
            gx, gy = u["grab"]
            overlay.marker(gx, gy, "grab", color=config.OSD_COLOR_GRAB, size=2)

        if ok:
            available += 1
    return available


def draw_config_legend(overlay, origin=(16, 200)):
    """Draw the offset values once, as a reference card."""
    rows = [
        f"SCAN_OFFSET_Y    = {config.SCAN_OFFSET_Y}",
        f"SCAN_OFFSET_X    = {config.SCAN_OFFSET_X}",
        f"SCAN_WIDTH       = {config.SCAN_WIDTH}  (h={config.SCAN_LINE_H})",
        f"UNIT_GRAB_X      = {config.UNIT_GRAB_X_OFFSET}",
        f"UNIT_GRAB_Y      = {config.UNIT_GRAB_Y_OFFSET}",
        f"SIMILARITY       = {config.AVAILABLE_SIMILARITY}",
        f"MIN_PIXELS       = {config.AVAILABLE_MIN_PIXELS}",
        f"K probe x        = {config.K_LEFT_X_FROM}..{config.K_LEFT_X_TO}",
    ]
    overlay.draw_hud("\n".join(rows), color="#00e5ff", origin=origin)


def draw_score_panel(overlay, screenshot, origin=(16, 340)):
    """Best score per template - tells you which threshold is the blocker.

    Shown whenever nothing matched, so an empty screen is never a mystery.
    """
    gray = cv2.cvtColor(screenshot, cv2.COLOR_BGR2GRAY)
    rows = []
    for unit_type, path, threshold in config.UNIT_TYPES:
        template = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
        if template is None:
            continue
        if (template.shape[0] > gray.shape[0] or template.shape[1] > gray.shape[1]):
            continue
        result = cv2.matchTemplate(gray, template, cv2.TM_CCOEFF_NORMED)
        best = float(cv2.minMaxLoc(result)[1])
        name = os.path.splitext(os.path.basename(path))[0]
        mark = "OK " if best >= threshold else "LOW"
        rows.append(f"{mark} {name:10s} {best:.3f} / need {threshold:.2f}")
    if rows:
        overlay.draw_hud("template scores (UNIT_TYPES) - nothing matched\n"
                         + "\n".join(rows), color="#ffcc00", origin=origin)

def hud_actionable(units, available, frame_time):
    return "\n".join([
        f"osd_tester  actionable    ESC to quit    {frame_time:.2f}s/frame",
        f"units {len(units)} / available {available}",
        f"target BGR{config.AVAILABLE_BGR}  sim {config.AVAILABLE_SIMILARITY:.2f}",
    ])


def run_actionable(overlay, interval, max_seconds):
    print("[tester] actionable mode: green box = available; press ESC to quit")
    started = time.time()
    while True:
        if esc_pressed():
            break
        if max_seconds is not None and time.time() - started >= max_seconds:
            break
        frame_started = time.time()

        screenshot = capture_frame(overlay)

        units = vision.find_actionable_units(screenshot)
        available = draw_actionable(overlay, units)
        draw_window_box(overlay)
        mx, my = local_mouse(screenshot)
        sample = draw_cursor(overlay, screenshot)
        ANCHOR_TOOL.update(screenshot)
        ANCHOR_TOOL.draw(overlay)
        overlay.draw_hud("\n".join([
            hud_actionable(units, available, time.time() - frame_started),
            hud_cursor(mx, my, sample),
            ANCHOR_TOOL.hud_text(),
        ]))
        draw_config_legend(overlay)
        if not units:
            draw_score_panel(overlay, screenshot)
        overlay.refresh()
        time.sleep(max(0.0, interval - (time.time() - frame_started)))


# ---------------------------------------------------------------- 模式四：annotate（默认）
def run_view(overlay, interval, max_seconds):
    """Unified view driven by the SHOW_* switches at the top of this file."""
    print("[tester] view mode: switches at the top of osd_tester.py control "
          "what is drawn; press ESC to quit")
    print(f"[tester]   units={SHOW_UNITS} hand={SHOW_HAND} legend={SHOW_LEGEND} "
          f"scores={SHOW_SCORE_PANEL} templates={SHOW_TEMPLATES}")
    started = time.time()
    while True:
        if esc_pressed():
            break
        if max_seconds is not None and time.time() - started >= max_seconds:
            break
        frame_started = time.time()

        screenshot = capture_frame(overlay)

        overlay.clear()
        draw_window_box(overlay)

        units, available, marks, cards = [], 0, [], []
        if SHOW_UNITS:
            units = vision.find_actionable_units(screenshot)
            available = draw_actionable(overlay, units, clear=False)
        if SHOW_HAND:
            marks = vision.find_k_marks(screenshot)
            cards = vision.find_playable_hand_cards(screenshot)
            draw_hand(overlay, marks, cards, clear=False)
        if SHOW_TEMPLATES:
            draw_all_templates(overlay, screenshot)

        frame_time = time.time() - frame_started
        mx, my = local_mouse(screenshot)
        sample = draw_cursor(overlay, screenshot)
        ANCHOR_TOOL.update(screenshot)
        ANCHOR_TOOL.draw(overlay)
        overlay.draw_hud("\n".join([
            f"osd_tester    ESC to quit    {frame_time:.2f}s/frame",
            f"units {len(units)} (available {available})   K marks {len(marks)}",
            f"K playable {len(cards)}",
            f"region={LAST_REGION}",
            hud_cursor(mx, my, sample),
            ANCHOR_TOOL.hud_text(),
        ]))
        if SHOW_LEGEND:
            draw_config_legend(overlay)
        if SHOW_SCORE_PANEL and SHOW_UNITS and not units:
            draw_score_panel(overlay, screenshot)
        overlay.refresh()
        time.sleep(max(0.0, interval - (time.time() - frame_started)))


def draw_all_templates(overlay, screenshot):
    """Draw every TEMPLATES hit box (noisy - for asset troubleshooting)."""
    for label, path, threshold, multi, min_dist in TEMPLATES:
        if not os.path.exists(path):
            continue
        template = cv2.imread(path, cv2.IMREAD_COLOR)
        if template is None:
            continue
        if multi:
            boxes = vision.find_all_matches(screenshot, template, threshold,
                                            min_dist, limit=MAX_BOXES_PER_TEMPLATE)
        else:
            best = vision.find_best_match(screenshot, template, threshold)
            boxes = [best] if best else []
        for x, y, w, h, score in boxes:
            overlay.draw_box(x, y, w, h, f"{label} {score:.2f}", "#aa88ff", width=1)


# ---------------------------------------------------------------- 模式三：手牌
def draw_hand(overlay, marks, cards, clear=True):
    """Annotate K marks and the colour probe line used for affordability."""
    if clear:
        overlay.clear()
    playable = {(c["x"], c["y"]) for c in cards}
    for mark in marks:
        x, y, w, h = mark["x"], mark["y"], mark["w"], mark["h"]
        line = vision.k_scan_line(x, y, w, h)
        ok = (x, y) in playable
        overlay.draw_box(x, y, w, h, "K", width=1,
                         color=config.OSD_COLOR_AVAILABLE if ok else config.OSD_COLOR_FAIL)
        if SHOW_PROBE_LINE:
            overlay.draw_line(line[0], line[1], line[2], line[3],
                              color=config.OSD_COLOR_OK if ok else config.OSD_COLOR_FAIL,
                              width=3 if ok else 1,
                              label=("Kprobe " + ("OK" if ok else "no"))
                              if SHOW_LINE_HITS else None)
        if SHOW_MARKERS:
            overlay.marker(x, y, None, color=config.OSD_COLOR_ANCHOR, size=2)
    return len(marks), len(cards)


def hud_hand(marks, cards, frame_time):
    return "\n".join([
        f"osd_tester  hand    ESC to quit    {frame_time:.2f}s/frame",
        f"K marks {marks} / playable {cards}",
        f"target BGR{config.K_MAIN_BGR}  dist<{config.K_COLOR_THRESHOLD}",
        f"probe x {config.K_LEFT_X_FROM}..{config.K_LEFT_X_TO}  "
        f"K_MIN_DIST {config.K_MIN_DIST}",
    ])


def run_hand(overlay, interval, max_seconds):
    print("[tester] hand mode: green = playable; press ESC to quit")
    started = time.time()
    while True:
        if esc_pressed():
            break
        if max_seconds is not None and time.time() - started >= max_seconds:
            break
        frame_started = time.time()

        screenshot = capture_frame(overlay)

        marks = vision.find_k_marks(screenshot)
        cards = vision.find_playable_hand_cards(screenshot)
        n_marks, n_cards = draw_hand(overlay, marks, cards)
        draw_window_box(overlay)
        mx, my = local_mouse(screenshot)
        sample = draw_cursor(overlay, screenshot)
        ANCHOR_TOOL.update(screenshot)
        ANCHOR_TOOL.draw(overlay)
        overlay.draw_hud(hud_hand(n_marks, n_cards, time.time() - frame_started)
                         + "\n" + hud_cursor(mx, my, sample)
                         + "\n" + ANCHOR_TOOL.hud_text())
        overlay.refresh()
        time.sleep(max(0.0, interval - (time.time() - frame_started)))


# ---------------------------------------------------------------- 一次性打印
def print_once(actionable=False, hand=False):
    screenshot = capture_frame()
    print(f"[tester] region={LAST_REGION} frame={screenshot.shape[1]}x{screenshot.shape[0]}")
    if hand:
        marks = vision.find_k_marks(screenshot)
        cards = vision.find_playable_hand_cards(screenshot)
        playable = {(c["x"], c["y"]) for c in cards}
        if not marks:
            print("[tester] no K mark found")
            return
        for m in marks:
            line = vision.k_scan_line(m["x"], m["y"], m["w"], m["h"])
            ok, hits, _ = vision.probe_k_color(screenshot, m)
            state = "playable" if (m["x"], m["y"]) in playable else "too expensive"
            print(f"K mark @({m['x']},{m['y']}) {m['w']}x{m['h']}  "
                  f"line {line}  hits {hits} -> {state}")
        print(f"[tester] {len(marks)} K mark(s), {len(cards)} playable")
        return
    if actionable:
        units = vision.find_actionable_units(screenshot)
        if not units:
            print("[tester] no unit found (type-icon templates did not match)")
            return
        for u in units:
            state = "Avail." if u["available"] else "not available"
            ax, ay = u["anchor"]
            gx, gy = u["grab"]
            print(f"{u['type']:10s} icon @({u['x']},{u['y']}) {u['w']}x{u['h']}  "
                  f"anchor({ax},{ay})  grab({gx},{gy})  "
                  f"hits {u['count']} px -> {state}  line {u['scan_line']}")
        print(f"[tester] {len(units)} unit(s), available "
              f"{sum(1 for u in units if u['available'])}")
        return

    for label, path, threshold, multi, min_dist in TEMPLATES:
        if not os.path.exists(path):
            continue
        template = cv2.imread(path, cv2.IMREAD_COLOR)
        if multi:
            boxes = vision.find_all_matches(screenshot, template, threshold,
                                            min_dist, limit=MAX_BOXES_PER_TEMPLATE)
        else:
            best = vision.find_best_match(screenshot, template, threshold)
            boxes = [best] if best else []
        print(f"{label:16s} {len(boxes)} hit(s): "
              + ", ".join(f"({b[0]},{b[1]}) {b[4]:.2f}" for b in boxes[:5]))


def main():
    args = sys.argv[1:]
    actionable = "--actionable" in args
    hand = "--hand" in args
    templates = "--templates" in args

    if "--windows" in args:
        for hwnd, title in window.list_windows():
            print(f"  {hwnd:>10}  {title}")
        return

    report_capture_mode()
    overlay = OSDOverlay()
    try:
        if "--once" in args:
            print_once(actionable=actionable, hand=hand)
        elif templates:
            run_templates(overlay, config.OSD_FRAME_INTERVAL, None)
        elif hand:
            run_hand(overlay, config.OSD_FRAME_INTERVAL, None)
        elif actionable:
            run_actionable(overlay, config.OSD_FRAME_INTERVAL, None)
        else:
            run_view(overlay, config.OSD_FRAME_INTERVAL, None)
    finally:
        overlay.close()
        print("[tester] exited")


if __name__ == "__main__":
    main()
