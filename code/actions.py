"""actions.py - 所有"对电脑做动作"的函数：截图、移动、点击、拖拽。

只做动作，不做识别。需要识别时问 vision（本文件单向依赖 vision，
vision 只有在需要截图时才延迟导入本文件，避免循环依赖）。
"""

import time

import cv2
import numpy as np
import pyautogui

import config
import vision
import window
from osd import osd_capture_begin, osd_capture_end, osd_set_offset

pyautogui.MINIMUM_DURATION = 0.01
pyautogui.MINIMUM_SLEEP = 0.005

# 当前截图区域 (x, y, w, h)；None = 全屏。
# 只由 refresh_capture_region() 更新 —— main.py 在关键节点调用它。
_CAPTURE_REGION = None


# ---------------------------------------------------------------- 窗口裁剪
def get_capture_region():
    return _CAPTURE_REGION


def refresh_capture_region(title=None):
    """重新查询游戏窗口的客户区，并同步叠加层偏移。

    只在关键节点调用（开始/结束回合/Continue/Confirm），不是每帧都查。
    找不到窗口时清空缓存并回退全屏，避免拿旧坐标截到错的地方。
    """
    global _CAPTURE_REGION

    if not config.CAPTURE_WINDOW_ONLY:
        _CAPTURE_REGION = None
        osd_set_offset(0, 0)
        return None

    rect = window.find_client_rect(title or config.WINDOW_TITLE)
    if rect is None:
        if _CAPTURE_REGION is not None:
            print(f'[actions] window "{title or config.WINDOW_TITLE}" lost, '
                  f'falling back to full screen')
        _CAPTURE_REGION = None
        osd_set_offset(0, 0)
        return None

    changed = rect != _CAPTURE_REGION
    _CAPTURE_REGION = rect
    osd_set_offset(rect[0], rect[1])
    if changed:
        print(f"[actions] capture window client {rect[2]}x{rect[3]} "
              f"at ({rect[0]},{rect[1]})")
    return rect


def to_screen_coords(x, y):
    """窗口相对坐标 -> 屏幕坐标（鼠标动作前必须换算）。"""
    if _CAPTURE_REGION is None:
        return x, y
    return x + _CAPTURE_REGION[0], y + _CAPTURE_REGION[1]


def to_window_coords(x, y):
    """屏幕坐标 -> 窗口相对坐标。"""
    if _CAPTURE_REGION is None:
        return x, y
    return x - _CAPTURE_REGION[0], y - _CAPTURE_REGION[1]


# ---------------------------------------------------------------- 截图
def take_screenshot(region=None):
    """截屏并转成 BGR。

    默认截 refresh_capture_region() 缓存下来的窗口客户区；找不到窗口时为全屏。
    OSD 开着且无法排除捕获时会先临时隐藏叠加层。
    """
    if region is None:
        region = _CAPTURE_REGION
    osd_capture_begin()
    try:
        screenshot = pyautogui.screenshot(region=region)
    finally:
        osd_capture_end()
    return cv2.cvtColor(np.array(screenshot), cv2.COLOR_RGB2BGR)


# ---------------------------------------------------------------- 鼠标动作
def move_cursor_to(x, y):
    pyautogui.moveTo(*to_screen_coords(x, y))


def move_cursor_by(dx, dy):
    pyautogui.move(dx, dy)


def click_at(x=None, y=None):
    if x is not None and y is not None:
        pyautogui.moveTo(*to_screen_coords(x, y))
        time.sleep(0.2)
    pyautogui.click()


def cursor_position():
    """鼠标位置，换算成窗口相对坐标（与 vision 的输出同一坐标系）。"""
    pos = pyautogui.position()
    return to_window_coords(pos[0], pos[1])


def drag_card(start_x, start_y, drop_x, drop_y, duration=config.DRAG_DURATION):
    """在 (start_x, start_y) 按下左键，拖到 (drop_x, drop_y) 松手。

    两个坐标都是窗口相对的，这里统一换算成屏幕坐标再动鼠标。
    """
    sx, sy = to_screen_coords(start_x, start_y)
    dx, dy = to_screen_coords(drop_x, drop_y)
    pyautogui.moveTo(sx, sy)
    time.sleep(config.SETTLE_BEFORE_DRAG)
    pyautogui.mouseDown()
    pyautogui.move(dx - sx, dy - sy, duration=duration)
    time.sleep(0.3)
    pyautogui.mouseUp()


def drag_mouse(start_x, start_y, drag_x, drag_y, duration=0.5):
    """按住左键并做相对位移（保留给旧的手工调试脚本）。"""
    pyautogui.moveTo(*to_screen_coords(start_x, start_y))
    pyautogui.mouseDown()
    pyautogui.move(drag_x, drag_y, duration=duration)
    time.sleep(0.3)
    pyautogui.mouseUp()


# ---------------------------------------------------------------- actions driven by recognition
def detect_and_click_button(image_path, threshold=0.8, screenshot=None):
    """Click the button centre when the template is on screen."""
    button_pos = vision.detect_button(image_path, threshold, screenshot)
    if button_pos:
        pyautogui.moveTo(*to_screen_coords(button_pos[0], button_pos[1]))
        time.sleep(0.5)
        pyautogui.click()
        return True
    return False


def move_cursor_to_icon(image_path, threshold=0.85):
    """Move the cursor onto the icon's centre; False when it is not on screen."""
    button_pos = vision.detect_button(image_path, threshold)
    if not button_pos:
        print(f"[actions] icon not found: {vision.template_label(image_path)}")
        return False
    pyautogui.moveTo(*to_screen_coords(button_pos[0], button_pos[1]))
    return True


def park_cursor():
    """Park the cursor where it cannot cover a card (called right after a drag).

    Prefers the settings icon - it is fixed and never covers hand or board.
    Falls back to empty screen space when the icon is not detectable.
    """
    if move_cursor_to_icon(config.setting_image_path):
        return True
    width, height = pyautogui.size()      # 兜底用整屏比例，不需要换算
    pyautogui.moveTo(int(width * config.PARK_X_RATIO),
                     int(height * config.PARK_Y_RATIO))
    return False
