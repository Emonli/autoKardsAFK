"""vision.py - 所有"看屏幕"的函数：模板匹配、可行动判定、目标定位。

约定：
  * 只接收/返回数据，不移动鼠标、不点击（动作在 actions.py）。
  * 带 screenshot 参数的函数都可以复用同一帧（多次识别不要重复截图）。
  * 不传 screenshot 时自己截一张（延迟导入 actions，避免循环依赖）。
"""

import os

import cv2
import numpy as np

import config
from osd import osd_box, osd_line


# ---------------------------------------------------------------- 基础工具
def _frame():
    """截一帧 BGR（延迟导入 actions：actions 顶层依赖 vision）。"""
    from actions import take_screenshot
    return take_screenshot()


def template_label(image_path):
    return os.path.splitext(os.path.basename(image_path))[0]


def color_similar(c1, c2, threshold=config.K_COLOR_THRESHOLD):
    """BGR 欧氏距离小于 threshold 视为同色。"""
    return np.linalg.norm(np.array(c1) - np.array(c2)) < threshold


def max_color_distance(similarity=config.AVAILABLE_SIMILARITY):
    """相似度门槛 -> 允许的最大 BGR 距离。"""
    return (1.0 - similarity) * float(np.sqrt(3.0) * 255.0)


# ---------------------------------------------------------------- 模板匹配
def find_best_match(screenshot, template, threshold=0.8):
    """返回 (x, y, w, h, score)，未达阈值返回 None。"""
    if screenshot is None or template is None:
        return None
    if template.shape[0] > screenshot.shape[0] or template.shape[1] > screenshot.shape[1]:
        return None
    result = cv2.matchTemplate(screenshot, template, cv2.TM_CCOEFF_NORMED)
    _, max_val, _, max_loc = cv2.minMaxLoc(result)
    if max_val < threshold:
        return None
    return (int(max_loc[0]), int(max_loc[1]),
            template.shape[1], template.shape[0], float(max_val))


def find_all_matches(screenshot, template, threshold=0.8, min_dist=30, limit=None):
    """返回所有达标匹配 [(x, y, w, h, score), ...]，按分数从高到低去重。"""
    if screenshot is None or template is None:
        return []
    if template.shape[0] > screenshot.shape[0] or template.shape[1] > screenshot.shape[1]:
        return []
    result = cv2.matchTemplate(screenshot, template, cv2.TM_CCOEFF_NORMED)
    loc = np.where(result >= threshold)
    points = sorted(zip(*loc[::-1]), key=lambda p: -result[p[1], p[0]])
    filtered = []
    for px, py in points:
        if all(np.linalg.norm(np.array((px, py)) - np.array(q[:2])) > min_dist
               for q in filtered):
            filtered.append((int(px), int(py),
                             template.shape[1], template.shape[0],
                             float(result[py, px])))
            if limit is not None and len(filtered) >= limit:
                break
    return filtered


def find_template_boxes(image_path, threshold, min_dist, screenshot=None):
    """Gray-scale multi-target match, returns [(x, y, w, h), ...]."""
    if screenshot is None:
        screenshot = _frame()
    template = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
    if template is None:
        print(f"[warn] cannot read template: {image_path}")
        return []
    img_gray = cv2.cvtColor(screenshot, cv2.COLOR_BGR2GRAY)
    matches = find_all_matches(img_gray, template, threshold, min_dist)
    return [(x, y, w, h) for x, y, w, h, _score in matches]


def find_all_template_positions(image_path, threshold, min_dist, screenshot=None):
    """Same as above but only top-left corners [(x, y), ...] (also drawn on OSD)."""
    boxes = find_template_boxes(image_path, threshold, min_dist, screenshot)
    if boxes:
        label = template_label(image_path)
        for x, y, w, h in boxes:
            osd_box(x, y, w, h, label)
    return [(x, y) for x, y, _, _ in boxes]


def button_present(image_path, threshold=0.8, screenshot=None):
    """Quiet match test: True if the template is on screen (no log, no OSD)."""
    if screenshot is None:
        screenshot = _frame()
    template = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
    if template is None:
        return False
    match = find_best_match(cv2.cvtColor(screenshot, cv2.COLOR_BGR2GRAY),
                            template, threshold)
    return match is not None


def detect_button(image_path, threshold=0.8, screenshot=None):
    """Find the best match and return its centre (cx, cy); None if not found."""
    if screenshot is None:
        screenshot = _frame()
    template = cv2.imread(image_path, cv2.IMREAD_COLOR)
    match = find_best_match(screenshot, template, threshold)
    if match is None:
        return None
    x, y, w, h, score = match
    center = (x + w // 2, y + h // 2)
    osd_box(x, y, w, h, f"{template_label(image_path)} {score:.2f}")
    print(f"[vision] button hit: {template_label(image_path)} "
          f"at {center} score={score:.2f}")
    return center


# ---------------------------------------------------------------- 单位
def find_unit_boxes(screenshot=None, y_band=None):
    """Locate board units by their type icon; also tells us the unit type.

    A single card can match several type templates (the icons look alike),
    so candidates are merged by distance and the highest score wins.
    Returns [{type, x, y, w, h, score}, ...].
    """
    if screenshot is None:
        screenshot = _frame()
    img_gray = cv2.cvtColor(screenshot, cv2.COLOR_BGR2GRAY)

    candidates = []
    for unit_type, path, threshold in config.UNIT_TYPES:
        template = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
        if template is None:
            print(f"[warn] cannot read template: {path}")
            continue
        for x, y, w, h, score in find_all_matches(
                img_gray, template, threshold, config.UNIT_SAME_TYPE_MIN_DIST):
            candidates.append((score, unit_type, x, y, w, h))

    candidates.sort(key=lambda c: -c[0])     # best match first
    units = []
    for score, unit_type, x, y, w, h in candidates:
        if any(max(abs(x - u["x"]), abs(y - u["y"])) <= config.UNIT_MIN_DIST
               for u in units):
            continue                          # already claimed by a better type
        units.append({"type": unit_type, "x": x, "y": y, "w": w, "h": h,
                      "score": round(float(score), 3)})

    if y_band is not None:
        units = [u for u in units if y_band[0] <= u["y"] <= y_band[1]]
    return units


def available_scan_line(x, y, w, h):
    """Type-icon box -> availability scan line (x0, y, x1, y).

    Anchor is the icon's top-left corner; the line sits SCAN_OFFSET_Y
    pixels above it, where the cost badge is. One pixel tall.
    """
    line_y = y - config.SCAN_OFFSET_Y
    return (x + config.SCAN_OFFSET_X, line_y,
            x + config.SCAN_OFFSET_X + config.SCAN_WIDTH, line_y)


def scan_available(screenshot, x, y, w, h,
                   similarity=config.AVAILABLE_SIMILARITY,
                   min_pixels=config.AVAILABLE_MIN_PIXELS):
    """Returns (is_available, hit_pixel_count, [(px, py), ...])."""
    x0, y0, x1, line_y = available_scan_line(x, y, w, h)
    x0, y0 = max(0, x0), max(0, y0)
    x1 = min(screenshot.shape[1], x1)
    y1 = min(screenshot.shape[0], y0 + config.SCAN_LINE_H)
    if x1 <= x0 or y1 <= y0:
        return False, 0, []

    region = screenshot[y0:y1, x0:x1].astype(np.float32)
    dist = np.linalg.norm(region - np.array(config.AVAILABLE_BGR, dtype=np.float32), axis=2)
    hits = dist <= max_color_distance(similarity)
    count = int(hits.sum())
    ys, xs = np.nonzero(hits)
    points = [(x0 + int(px), y0 + int(py)) for py, px in zip(ys, xs)]
    return count >= min_pixels, count, points


def find_actionable_units(screenshot=None, y_band=None):
    """All board units plus available or not.

    Item: {type, x, y, w, h, available, count, points, scan_line,
           anchor, grab}
    anchor = icon top-left (the reference point for all offsets).
    """
    if screenshot is None:
        screenshot = _frame()
    results = []
    for unit in find_unit_boxes(screenshot, y_band):
        x, y, w, h = unit["x"], unit["y"], unit["w"], unit["h"]
        available, count, points = scan_available(screenshot, x, y, w, h)
        scan = available_scan_line(x, y, w, h)
        # One line for the sample; label only on units that pass, to stay clean.
        osd_line(scan[0], scan[1], scan[2], scan[3],
                 color=config.OSD_COLOR_SCAN if available else config.OSD_COLOR_FAIL,
                 width=2 if available else 1)
        if available:
            osd_box(x, y, w, h, f"{unit['type']} Avail.",
                    color=config.OSD_COLOR_AVAILABLE)
        grab = (x + config.UNIT_GRAB_X_OFFSET, y + config.UNIT_GRAB_Y_OFFSET)
        unit.update({
            "available": available, "count": count, "points": points,
            "scan_line": scan, "anchor": (x, y), "grab": grab, "type": unit["type"],
        })
        results.append(unit)
    return results


def available_units_filter(screenshot=None, y_band=None, ignore_type=None):
    """Only units that can still act this turn."""
    return [u for u in find_actionable_units(screenshot, y_band) if u["available"] and u["type"] not in ignore_type]


# ---------------------------------------------------------------- 手牌
def find_k_marks(screenshot):
    """All K marks, de-duplicated across k.png and k_2.png.

    Both files show the same cost-badge letter in slightly different
    shapes; a single card must only ever be counted once.
    """
    img_gray = cv2.cvtColor(screenshot, cv2.COLOR_BGR2GRAY)
    candidates = []
    for path, threshold in config.K_VARIANTS:
        template = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
        if template is None:
            print(f"[warn] cannot read template: {path}")
            continue
        for x, y, w, h, score in find_all_matches(
                img_gray, template, threshold, config.UNIT_SAME_TYPE_MIN_DIST):
            candidates.append((score, x, y, w, h))

    candidates.sort(key=lambda c: -c[0])
    marks = []
    for score, x, y, w, h in candidates:
        if any(max(abs(x - m["x"]), abs(y - m["y"])) <= config.K_MIN_DIST
               for m in marks):
            continue
        marks.append({"x": x, "y": y, "w": w, "h": h})
    return marks


def k_scan_line(x, y, w, h):
    """K mark box -> colour probe line (x0, y, x1, y).

    One pixel tall, at the mark's vertical centre, spanning the
    K_LEFT_X_FROM..K_LEFT_X_TO window left of the mark.
    """
    line_y = y + h // 2
    return (x + config.K_LEFT_X_FROM, line_y,
            x + config.K_LEFT_X_TO, line_y)


def probe_k_color(screenshot, mark):
    """Sample the colour strip left of a K mark.

    Returns (is_affordable, hit_count, line) where line is the drawn
    segment so callers/OSD can show exactly what was tested.
    """
    x, y, w, h = mark["x"], mark["y"], mark["w"], mark["h"]
    x0, line_y, x1, _ = k_scan_line(x, y, w, h)
    if not (0 <= line_y < screenshot.shape[0]):
        return False, 0, (x0, line_y, x1, line_y)

    hits = 0
    for px in range(max(0, x0), min(screenshot.shape[1], x1)):
        if color_similar(screenshot[line_y, px], config.K_MAIN_BGR):
            hits += 1
    return hits > 0, hits, (x0, line_y, x1, line_y)


def find_playable_hand_cards(screenshot=None):
    """Hand cards that are affordable and playable.

    Rule: the colour strip left of the K mark must contain the amber
    cost colour. The strip is drawn as one line on the OSD.
    Item: {x, y, w, h, probe, line, hits, grab}; grab is the drag point.
    """
    if screenshot is None:
        screenshot = _frame()
    cards = []
    for mark in find_k_marks(screenshot):
        affordable, hits, line = probe_k_color(screenshot, mark)
        if affordable:
            osd_line(line[0], line[1], line[2], line[3],
                     color=config.OSD_COLOR_K_LINE, width=2)
            osd_box(mark["x"], mark["y"], mark["w"], mark["h"], "Avail.",
                    color=config.OSD_COLOR_AVAILABLE)
            cards.append({"x": mark["x"], "y": mark["y"],
                          "w": mark["w"], "h": mark["h"],
                          "probe": (line[0], line[1]), "line": line,
                          "hits": hits, "grab": (mark["x"], mark["y"])})
        else:
            osd_line(line[0], line[1], line[2], line[3],
                     color=config.OSD_COLOR_FAIL, width=1)
    return cards


# ---------------------------------------------------------------- 战场目标
def find_hqs(screenshot=None):
    """所有总部，按 y 排序：y 小的是敌方，y 大的是我方。"""
    return sorted(
        find_all_template_positions(config.HQ_image_path,
                                    config.HQ_THRESHOLD, config.HQ_MIN_DIST, screenshot),
        key=lambda p: p[1])


def find_be_guards(screenshot=None):
    """所有"总部被守护"标记，跨变体合并去重。

    be_guard.png 与 be_guard_2.png 是同一标记的两种形状；
    同一处标记只应返回一次，否则会重复触发"被守护"判定。
    """
    if screenshot is None:
        screenshot = _frame()
    img_gray = cv2.cvtColor(screenshot, cv2.COLOR_BGR2GRAY)
    candidates = []
    for path, threshold in config.BE_GUARD_VARIANTS:
        template = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
        if template is None:
            print(f"[warn] cannot read template: {path}")
            continue
        for x, y, _w, _h, score in find_all_matches(
                img_gray, template, threshold, config.UNIT_SAME_TYPE_MIN_DIST):
            candidates.append((score, x, y))

    candidates.sort(key=lambda c: -c[0])
    marks = []
    for score, x, y in candidates:
        if any(max(abs(x - mx), abs(y - my)) <= config.BE_GUARD_MIN_DIST
               for mx, my in marks):
            continue
        marks.append((x, y))
    for mx, my in marks:
        osd_box(mx, my, 23, 25, "be_guard")
    return marks


def find_enemy_hq(screenshot=None):
    """敌方总部坐标；找不到（不足两个总部）返回 None。"""
    hqs = find_hqs(screenshot)
    if len(hqs) < 2:
        return None
    return hqs[0]


def find_attack_target(screenshot=None):
    """这一拖该落在哪：敌方总部，或替它挡刀的守护单位。

    返回 dict {x, y, what, hq} 或 None。hq 是敌方总部的原始坐标
    （用来判断哪些单位站在可攻击的位置上）。每次调用都重新识别 ——
    拖完一张后场面会变，不能复用上一轮的目标。
    """
    if screenshot is None:
        screenshot = _frame()
    enemy_hq = find_enemy_hq(screenshot)
    if enemy_hq is None:
        return None

    target = {
        "x": enemy_hq[0] + config.ENEMY_HQ_X_OFFSET,
        "y": enemy_hq[1] + config.ENEMY_HQ_Y_OFFSET,
        "what": "enemy-HQ",
        "hq": (enemy_hq[0], enemy_hq[1]),
    }
    # 敌方总部被守护时，先打最近的那个守护单位
    be_guards = find_be_guards(screenshot)
    hq_x, hq_y = enemy_hq
    guarded = any(hq_x < gx < hq_x + config.BE_GUARD_WINDOW_X_AFTER and gy < hq_y
                  for gx, gy in be_guards)
    if not guarded:
        return target

    guards = find_all_template_positions(
        config.guard_image_path, config.GUARD_THRESHOLD,
        config.GUARD_MIN_DIST, screenshot)
    guards = [(gx, gy) for gx, gy in guards
              if gy < hq_y
              and hq_x - config.GUARD_WINDOW_X_BEFORE < gx < hq_x + config.GUARD_WINDOW_X_AFTER]
    if not guards:
        print("[vision] enemy HQ is guarded but no guard found -> attack HQ anyway")
        return target

    guard_x, guard_y = min(guards, key=lambda p: p[0])
    print(f"[vision] enemy HQ guarded -> attack guard at ({guard_x},{guard_y})")
    return {
        "x": guard_x + config.GUARD_X_OFFSET,
        "y": guard_y + config.GUARD_Y_OFFSET,
        "what": "guard",
        "hq": (hq_x, hq_y),
    }


def filter_attackers(units, enemy_hq):
    """从"可行动单位"里挑出在攻击位置上的（我方半场，敌方总部下方）。"""
    cutoff_y = enemy_hq[1] + config.ENEMY_CUTOFF_Y_OFFSET
    return [u for u in units if u["y"] >= cutoff_y]


def find_attackers(screenshot=None):
    """能行动、而且在我方半场（敌方总部下方）的单位。"""
    if screenshot is None:
        screenshot = _frame()
    enemy_hq = find_enemy_hq(screenshot)
    if enemy_hq is None:
        return []
    return filter_attackers(available_units_filter(screenshot), enemy_hq)
