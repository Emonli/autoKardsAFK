"""main.py - Auto-play loop for KARDS.

Layout:
    config.py    parameters and image paths
    vision.py    recognition (template match, availability, target picking)
    actions.py   mouse/screenshot actions
    osd.py       debug overlay
    main.py      orchestration: what to do when, retries, win/lose record

All three drag actions share one shape:
    loop: scan screen -> filter draggable -> none? stop -> drag left-most -> repeat
Every iteration re-scans, because cards shift after each successful drag.
"""

import os
import random
import time

import pyautogui

import actions
import config
import osd
import vision
from osd import DebugOSD, enable_dpi_awareness, osd_hud


# ---------------------------------------------------------------- OSD
def start_osd():
    """Open the debug overlay when config.USE_OSD is on; never fatal."""
    if not config.USE_OSD or osd.get_current() is not None:
        return osd.get_current()
    try:
        enable_dpi_awareness()
        overlay = DebugOSD(hold_seconds=config.OSD_HOLD_SECONDS)
        if not overlay.start():
            print(f"[osd] unavailable, continuing without overlay: {overlay.error}")
            return None
        osd.set_current(overlay)
        if not overlay.capture_excluded:
            print("[osd] capture exclusion unsupported; overlay will be hidden "
                  "before every screenshot")
        print("[osd] overlay enabled")
        return overlay
    except Exception as exc:
        print(f"[osd] start failed, continuing without overlay: {exc}")
        return None


def stop_osd():
    overlay = osd.get_current()
    if overlay is not None:
        overlay.stop()
        osd.set_current(None)


# ---------------------------------------------------------------- game window
def refresh_game_window(node_name):
    """Re-measure the game window at a key node.

    The client rect is only re-queried at start / confirm / endturn /
    continue - never per frame - so the loop keeps using the cached region
    and stays fast.
    """
    if not config.CAPTURE_WINDOW_ONLY:
        return None
    rect = actions.refresh_capture_region()
    if rect is None:
        print(f"[main] {node_name}: game window not found, using full screen")
    return rect


# ---------------------------------------------------------------- match record
def init_match_record(path=config.RECORD_PATH):
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8") as f:
            f.write("0 win\n")
            f.write("0 lose\n")
            f.write("0 unknow\n")


def read_match_record(path=config.RECORD_PATH):
    record = {}
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            num, label = line.strip().split()
            record[label] = int(num)
    return record


def update_match_record(label, delta, path=config.RECORD_PATH):
    record = read_match_record(path)
    if label in record:
        record[label] += delta
    with open(path, "w", encoding="utf-8") as f:
        for key, value in record.items():
            f.write(f"{value} {key}\n")


# ---------------------------------------------------------------- drag loop
def drag_start_point(target):
    """Drag start point: prefer the card-internal point, else the box corner."""
    return target.get("grab") or (target["x"], target["y"])


def run_drag_loop(find_movable, drop_for, name,
                  max_drags=8,
                  settle=config.POST_DRAG_SLEEP,
                  stop_on_continue=False,
                  after_drag=None,
                  empty_retries=2,
                  empty_retry_sleep=0.8,
                  on_empty=None):
    """scan screen -> filter draggable -> none? stop -> drag left-most -> repeat.

    find_movable()   returns draggable items, each needs "x", "y", optional "grab".
    drop_for(item)   returns (x, y); None means skip this item.
    after_drag(item) optional clean-up after a drag.
    empty_retries    re-scan a few times before giving up (drag/attack animations).
    on_empty()       called once on give-up to explain why nothing was found.
    """
    dragged = 0
    skipped = []              # [(x, y), ...]; radius match tolerates card jitter
    attempts = []             # [{"x", "y", "n"}, ...]; merged by the same radius
    max_attempts = 2          # two tries per position: retry once, never loop
    radius = config.SKIP_RADIUS

    def near(x, y, px, py):
        return abs(x - px) <= radius and abs(y - py) <= radius

    def is_skipped(item):
        return any(near(item["x"], item["y"], sx, sy) for sx, sy in skipped)

    def attempt_record(item):
        for rec in attempts:
            if near(item["x"], item["y"], rec["x"], rec["y"]):
                return rec
        rec = {"x": item["x"], "y": item["y"], "n": 0}
        attempts.append(rec)
        return rec

    while dragged < max_drags:
        found = []
        for retry in range(empty_retries + 1):
            found = list(find_movable())
            if found:
                break
            if retry < empty_retries:
                time.sleep(empty_retry_sleep)   # screen still animating

        targets = [t for t in found if not is_skipped(t)]
        if not targets:
            if found:
                print(f"[{name}] all {len(found)} target(s) already tried, done")
            else:
                if on_empty is not None:
                    on_empty()
                print(f"[{name}] no draggable target after {empty_retries} "
                      f"re-scan(s), done")
            return dragged

        if stop_on_continue and vision.button_present(config.continue_image_path):
            print(f"[{name}] continue button shown, done")
            return dragged

        target = min(targets, key=lambda t: t["x"])      # left-most first
        drop = drop_for(target)
        if drop is None:
            print(f"[{name}] no drop point for ({target['x']},{target['y']}), skip")
            skipped.append((target["x"], target["y"]))
            continue

        start_x, start_y = drag_start_point(target)
        draw_target_marker(drop)
        kind = f" {target['type']}" if target.get("type") else ""
        print(f"[{name}] drag{kind} ({start_x},{start_y}) -> {drop}")
        actions.drag_card(start_x, start_y, drop[0], drop[1])
        dragged += 1
        # Park the cursor first: leaving it on a card hides the art and
        # triggers the hover panel, which breaks the next scan.
        if config.PARK_CURSOR_AFTER_DRAG:
            actions.park_cursor()
        if after_drag is not None:
            after_drag(target)
        time.sleep(settle)

        # Card still in place = the drag did not take effect
        # (not enough kredits / illegal drop / grab point missed).
        rec = attempt_record(target)
        rec["n"] += 1
        if rec["n"] >= max_attempts:
            skipped.append((rec["x"], rec["y"]))

    print(f"[{name}] reached limit of {max_drags} drag(s), done")
    return dragged


def draw_target_marker(drop):
    overlay = osd.get_current()
    if overlay is not None:
        overlay.point(drop[0], drop[1], "target")


# ---------------------------------------------------------------- drag actions
def play_hand_cards():
    """Play hand cards: only affordable ones, left-most first."""
    state = {"x_offset": 0, "count": 0}

    def find_movable():
        return vision.find_playable_hand_cards()

    def drop_for(card):
        return (card["x"] + state["x_offset"] + config.HAND_DRAG_DX,
                card["y"] + config.HAND_DRAG_DY)

    def after_drag(_card):
        # Shift the drop point sideways so cards do not stack on one spot.
        state["x_offset"] += (config.HAND_X_OFFSET_A if state["count"] % 2 == 0
                              else config.HAND_X_OFFSET_B)
        state["count"] += 1

    return run_drag_loop(find_movable, drop_for, "hand",
                         max_drags=config.MAX_HAND_DRAWS,
                         after_drag=after_drag)


def advance_units_to_frontline():
    """Move able units to the frontline, left-most first."""
    def find_movable():
        shot = actions.take_screenshot()
        setting = vision.detect_button(config.setting_image_path, 0.8, shot)
        if setting is None:
            print("[front] settings icon not found, skip")
            return []
        band = (setting[1] + config.SUPPORT_LINE_Y_MIN_OFFSET,
                setting[1] + config.SUPPORT_LINE_Y_MAX_OFFSET)
        target = (setting[0] + config.FRONTLINE_X_OFFSET,
                  setting[1] + config.FRONTLINE_Y_OFFSET)
        units = vision.available_units_filter(shot, y_band=band, ignore_type=config.IGNORE_TYPE_ADVANCE_FRONTLINE)
        for unit in units:
            unit["drop"] = target
        return units

    return run_drag_loop(find_movable, lambda u: u["drop"], "front",
                         max_drags=config.MAX_UNIT_ADVANCES,
                         stop_on_continue=True)


def attack_enemy_hq():
    """Attack with able units; the drop target is recomputed every round.

    Re-scanning each round matters: after a unit attacks its badge turns
    grey, and the board may shift, so cached coordinates drag empty.
    """
    why = {"text": ""}

    def find_movable():
        shot = actions.take_screenshot()
        units = vision.find_actionable_units(shot)
        movable = [u for u in units if u["available"]]
        target = vision.find_attack_target(shot)
        if target is None:
            why["text"] = "[attack] enemy HQ not found (both HQs must be visible)"
            return []
        if not units:
            why["text"] = "[attack] no unit detected on the board"
            return []
        if not movable:
            why["text"] = (f"[attack] {len(units)} unit(s) on board but no orange "
                           f"badge (already acted or cannot pay)")
            return []
        attackers = vision.filter_attackers(movable, target["hq"])
        if not attackers:
            why["text"] = (f"[attack] {len(units)} unit(s), {len(movable)} able, "
                           f"all above the enemy HQ -> not in attack position")
            return []
        print(f"[attack] {len(units)} unit(s), {len(movable)} able, "
              f"{len(attackers)} can attack -> target {target['what']}")
        drop = (target["x"], target["y"])
        for unit in attackers:
            unit["drop"] = drop
        return attackers

    return run_drag_loop(find_movable, lambda u: u["drop"], "attack",
                         max_drags=config.MAX_ATTACKS,
                         stop_on_continue=True,
                         on_empty=lambda: print(why["text"]))


# ---------------------------------------------------------------- end turn
def park_cursor_neutral():
    """Move the cursor to empty space: a hover panel can cover the button."""
    width, height = pyautogui.size()
    pyautogui.moveTo(int(width * config.PARK_X_RATIO),
                     int(height * config.PARK_Y_RATIO))


def end_turn_visible(screenshot=None, threshold=config.ENDTURN_THRESHOLD):
    """Is the end-turn button on screen (either template)?"""
    if screenshot is None:
        screenshot = actions.take_screenshot()
    return (vision.button_present(config.endturn_image_path, threshold, screenshot)
            or vision.button_present(config.endturn2_image_path, threshold, screenshot))


def wait_until_end_turn_gone(timeout=config.ENDTURN_CONFIRM_TIMEOUT):
    """Poll until the button disappears; True when it is really gone."""
    deadline = time.time() + timeout
    while True:
        park_cursor_neutral()          # keep our own cursor from hovering the button
        if not end_turn_visible():
            return True
        if time.time() >= deadline:
            return False
        time.sleep(config.ENDTURN_CONFIRM_POLL)


def click_end_turn():
    """Click end-turn and confirm the button actually disappeared.

    Detection and clicking must share one threshold: with 0.7 for detection
    and 0.8 for clicking, a score in between makes the engine believe it may
    act while every click silently misses the button.
    """
    refresh_game_window("endturn")
    for attempt in range(1, config.ENDTURN_CLICK_TRIES + 1):
        park_cursor_neutral()          # leave hover zones before matching
        clicked = False
        for path in (config.endturn_image_path, config.endturn2_image_path):
            if actions.detect_and_click_button(path, config.ENDTURN_THRESHOLD):
                clicked = True
                print(f"[endturn] clicked {vision.template_label(path)} "
                      f"(try {attempt}/{config.ENDTURN_CLICK_TRIES})")
                break
        if not clicked:
            print(f"[endturn] button not clickable "
                  f"(try {attempt}/{config.ENDTURN_CLICK_TRIES})")
        time.sleep(config.ENDTURN_VERIFY_SLEEP)
        if wait_until_end_turn_gone():
            print("[endturn] button gone, turn ended")
            return True
        print("[endturn] button still visible, retrying")
        time.sleep(config.ENDTURN_CLICK_GAP)
    print("[endturn] WARNING: button still visible after all tries, giving up")
    return False


# ---------------------------------------------------------------- misc actions
def send_chat_message(chat_image_path):
    """Occasionally send a chat line (makes the run look less robotic)."""
    chat_pos = vision.detect_button(chat_image_path)
    if not chat_pos:
        print("[chat] chat button not found")
        return
    if random.randint(1, 4) != 1:
        print("[chat] skipping this time")
        return
    actions.detect_and_click_button(chat_image_path)
    pyautogui.move(-60, -random.randint(90, 230))
    time.sleep(1)
    pyautogui.click()


def dismiss_result_screens():
    """Reward/summary screen: click Continue, fall back to Receive."""
    for _ in range(5):
        time.sleep(2)
        if not actions.detect_and_click_button(config.continue_image_path):
            actions.detect_and_click_button(config.receive_image_path)
        pyautogui.move(-100, 0)


# ---------------------------------------------------------------- main flow
def main():
    start_osd()
    osd_hud("kards: running")
    time.sleep(5)
    init_match_record()

    # Start button
    refresh_game_window("start")
    osd_hud("kards: waiting for start")
    vision.detect_button(config.start_image_path, 0.95)
    print("[main] looking for the start button")
    while True:
        if actions.detect_and_click_button(config.start_image_path):
            print("[main] start clicked")
            time.sleep(2)
            break

    # Confirm button
    refresh_game_window("confirm")
    osd_hud("kards: waiting for confirm")
    while True:
        if actions.detect_and_click_button(config.confirm_image_path):
            print("[main] confirm clicked, countdown started")
            break
        time.sleep(1)
        pyautogui.click()

    if random.choice([True, False]):
        print("[main] plan: surrender this game")
        countdown_time = 60 * 15
    else:
        print("[main] plan: play the full game")
        countdown_time = 6000
    start_time = time.time()

    while time.time() - start_time < countdown_time:
        osd_hud("kards: checking endturn / continue")
        refresh_game_window("endturn/continue")        # key node: re-measure once here
        shot = actions.take_screenshot()      # one frame for all three checks
        endturn_pos = (vision.button_present(config.endturn_image_path,
                                             config.ENDTURN_THRESHOLD, shot)
                       or vision.button_present(config.endturn2_image_path,
                                                config.ENDTURN_THRESHOLD, shot))
        continue_pos = vision.button_present(config.continue_image_path, 0.8, shot)

        if continue_pos:
            refresh_game_window("continue")
            while True:
                if vision.detect_button(config.victory_image_path):
                    update_match_record("win", 1)
                elif vision.detect_button(config.defeated_image_path):
                    update_match_record("lose", 1)
                else:
                    update_match_record("unknow", 1)
                if actions.detect_and_click_button(config.continue_image_path):
                    dismiss_result_screens()
                    break
            print("[main] match finished, restarting")
            return  # leave main() and start over

        if endturn_pos:
            print("[main] our turn")
            osd_hud("kards: our turn")
            time.sleep(2)
            send_chat_message(config.chat_image_path)
            
            osd_hud("kards: playing hand cards")
            play_hand_cards()
            osd_hud("kards: units to frontline")
            advance_units_to_frontline()
            osd_hud("kards: attacking enemy HQ again")
            attack_enemy_hq()

            wait_time = 1 if countdown_time == 900 else random.randint(1, 2)
            print(f"[main] waiting {wait_time}s before ending the turn")
            time.sleep(wait_time)

            click_end_turn()
            pyautogui.move(config.ARROW_PARK_DX, 0)

        time.sleep(1)  # check the board once per second

    osd_hud("kards: surrendering")
    actions.detect_and_click_button(config.setting_image_path)
    time.sleep(2)
    actions.detect_and_click_button(config.surrender_image_path)
    update_match_record("lose", 1)
    pyautogui.move(config.ARROW_PARK_DX, 0)
    time.sleep(6)
    while True:
        if actions.detect_and_click_button(config.continue_image_path):
            dismiss_result_screens()
            break


if __name__ == '__main__':
    try:
        while True:
            main()
    finally:
        stop_osd()
