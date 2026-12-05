"""Joystick Mapper - map axes, buttons and hats from any number of devices (incl. the
SpaceNavigator) onto vJoy devices. Several inputs on one vJoy axis are added together.
While this window is open it also feeds vJoy (switch with the Output button).

    python mapper_ui.py                    # open the editor
    python mapper_ui.py --import file.xml  # start by importing a Joystick Gremlin profile
"""
import argparse
import os
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ERROR_LOG = os.path.join(HERE, "mapper_error.log")


def fatal(message, details=""):
    """Show an error even when started without a console (Start Menu shortcut), then exit."""
    try:
        with open(ERROR_LOG, "w", encoding="utf-8") as f:
            f.write(message + "\n\n" + details)
    except OSError:
        pass
    print(message, details, sep="\n", file=sys.stderr)
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, message + f"\n\nDetails were written to:\n{ERROR_LOG}",
                                         "Joystick Mapper", 0x10)
    except Exception:
        pass
    sys.exit(1)


try:
    import mapper_core as core  # sets SDL env vars before pygame is imported
    import pygame
    from gremlin_import import import_profile
    from mapper_core import (AXIS_LABELS, CONFIG_PATH, DEADZONES, HAT_ARROWS, HAT_DIRS, MAX_XBOX, PRESET_CURVES,
                             IN_RANGE_LABELS, IN_RANGES, OUT_HALF_LABELS, OUT_HALVES, SPACENAV_ID, VJOY_AXES,
                             XBOX_AXES, XBOX_AXIS_LABELS, XBOX_BUTTONS, XBOX_TRIGGERS, Inputs, VJoyOutput,
                             XboxOutput, all_outputs, apply_calibration, compute_outputs, compute_xbox, curve_label, default_config,
                             input_key, load_config, save_config, vjoy_out, xbox_out)
except ImportError as e:
    fatal(f"A required Python package is missing: {e.name or e}\n\n"
          f"Run install.bat in the Joystick Mapper folder, then start it again.", traceback.format_exc())

# Cockpit theme: shades of gray. The only colors left are status: green = being sent, red = problem.
BG = (12, 12, 13)
PANEL = (21, 21, 23)
ROW = (32, 32, 35)
BUTTON = (50, 50, 54)
DISABLED = (28, 28, 30)
TEXT = (226, 226, 229)
DIM = (136, 136, 141)
ACCENT = (206, 206, 211)        # light gray: selection, headings, input bars
BUTTON_ACTIVE = (84, 84, 90)    # active/selected button backgrounds
HOT = (255, 255, 255)           # white: input that is moving / pressed
HOT_BG = (66, 66, 71)
MAPPED_BG = (48, 48, 53)        # button cells that are mapped somewhere
BAR_GRAY = (96, 96, 101)        # output preview bars by default
CARD = (24, 24, 26)             # background of one output's group on the right
CARD_EDGE = (66, 66, 71)
CARD_LINE = (42, 42, 45)        # separators inside a card
BAR_BG = (8, 8, 9)
TICK = (78, 78, 83)
GOOD = (124, 204, 120)
WARN = (236, 92, 80)
ADD_TINT = (40, 40, 44)         # rows the selected input can be added to
SELECT = (104, 156, 224)        # blue: the input you clicked, and everything on the right that belongs to it
SELECT_BG = (24, 44, 71)        # #182c47 - behind its mappings on the right
SELECT_BTN = (34, 62, 100)      # "+ Add" / "Map" buttons it can be added with (a step lighter than #182c47)
GLOW = 1.5
MOVE_THRESHOLD = 0.10
ROW_H = 28
DRAW_INTERVAL = 1 / 60


def blend(c1, c2, a):
    return tuple(int(c1[i] * (1 - a) + c2[i] * a) for i in range(3))


# ---------------------------------------------------------------- cockpit drawing helpers
def chamfer(surf, color, rect, width=0, border_radius=4):
    """Rectangle with the top-left and bottom-right corners cut at 45 degrees (replaces rounded rects)."""
    r = pygame.Rect(rect)
    c = min(border_radius + 3, r.h // 2, r.w // 2)
    if c <= 1:
        pygame.draw.rect(surf, color, r, width)
        return
    pts = [(r.x + c, r.y), (r.right - 1, r.y), (r.right - 1, r.bottom - 1 - c),
           (r.right - 1 - c, r.bottom - 1), (r.x, r.bottom - 1), (r.x, r.y + c)]
    pygame.draw.polygon(surf, color, pts, width)


def brackets(surf, color, rect, n=8, w=2):
    """Corner brackets around a rect - the cockpit-style 'selected' marker."""
    x0, y0, x1, y1 = rect.left, rect.top, rect.right - 1, rect.bottom - 1
    for cx, cy, dx, dy in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)):
        pygame.draw.line(surf, color, (cx, cy), (cx + dx * n, cy), w)
        pygame.draw.line(surf, color, (cx, cy), (cx, cy + dy * n), w)


# Soft glow: things that should glow are collected while drawing, then blurred and added on top.
GLOWS = []
NO_GLOW = (BAR_GRAY,)


def add_glow(surf, rect, color, strength=0.5):
    r = pygame.Rect(rect).clip(surf.get_clip())
    if r.w > 0 and r.h > 0:
        GLOWS.append((r, color, strength))


_GLOW_CACHE = {}
GLOW_MARGIN = 24  # how far the glow spreads (px)


def _glow_sprite(w, h, color, scale=8, radius=2):
    """A blurred halo for a w x h rect, made small and scaled up (cheap), cached by size and color."""
    w, h = max(4, (w + 3) // 4 * 4), max(4, (h + 3) // 4 * 4)  # quantize so moving bars hit the cache
    key = (w, h, color)
    spr = _GLOW_CACHE.get(key)
    if spr is None:
        m = GLOW_MARGIN
        small = pygame.Surface(((w + 2 * m) // scale + 1, (h + 2 * m) // scale + 1))
        small.fill(color, pygame.Rect(m // scale, m // scale, max(1, w // scale), max(1, h // scale)))
        small = pygame.transform.gaussian_blur(small, radius)
        spr = pygame.transform.smoothscale(small, (small.get_width() * scale, small.get_height() * scale))
        if len(_GLOW_CACHE) > 2000:
            _GLOW_CACHE.clear()
        _GLOW_CACHE[key] = spr
    return spr


def apply_glow(screen):
    for r, color, strength in GLOWS:
        c = tuple(min(255, int(ch * strength)) for ch in color)
        screen.blit(_glow_sprite(r.w, r.h, c), (r.x - GLOW_MARGIN, r.y - GLOW_MARGIN),
                    special_flags=pygame.BLEND_RGB_ADD)


SEG = 5  # bar segment width (px)


def _segments(surf, rect, fill):
    """Cuts the filled part of a bar into segments, like a power meter."""
    start = rect.x + ((fill.x - rect.x) // SEG + 1) * SEG - 1
    for x in range(start, fill.right, SEG):
        pygame.draw.line(surf, BAR_BG, (x, fill.y), (x, fill.bottom - 1))


def _ticks(surf, rect, center=True):
    for f in (0.0, 0.25, 0.5, 0.75, 1.0):
        x = rect.x + int(f * (rect.w - 1))
        pygame.draw.line(surf, TICK, (x, rect.bottom + 1), (x, rect.bottom + (3 if f in (0.0, 0.5, 1.0) else 2)))


def draw_bar(surf, rect, v, color):
    pygame.draw.rect(surf, BAR_BG, rect)
    cx = rect.x + rect.w // 2
    w = int(abs(v) * rect.w / 2)
    fill = pygame.Rect(cx if v >= 0 else cx - w, rect.y, w, rect.h)
    if w > 0:
        pygame.draw.rect(surf, color, fill)
        _segments(surf, rect, fill)
        if color not in NO_GLOW:
            add_glow(surf, fill, color)
    _ticks(surf, rect)
    pygame.draw.line(surf, DIM, (cx, rect.y - 2), (cx, rect.bottom + 1))


def draw_bar01(surf, rect, v, color):
    pygame.draw.rect(surf, BAR_BG, rect)
    fill = pygame.Rect(rect.x, rect.y, int(v * rect.w), rect.h)
    if fill.w > 0:
        pygame.draw.rect(surf, color, fill)
        _segments(surf, rect, fill)
        if color not in NO_GLOW:
            add_glow(surf, fill, color)
    _ticks(surf, rect)


APP_ID = "JoystickMapper.Editor"
ICON_SVG = os.path.join(HERE, "Icon.svg")


def load_font(files, size):
    """Loads a font file from the Windows font folder by name. (pygame's lookup by family name
    picks Segoe UI *Light* for "segoeui", which is hard to read.)"""
    folder = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Fonts")
    for name in files:
        path = os.path.join(folder, name)
        if os.path.exists(path):
            try:
                return pygame.font.Font(path, size)
            except (OSError, pygame.error):
                pass
    return pygame.font.SysFont("arial", size)


def set_taskbar_identity():
    """Without this, Windows groups the window under python.exe and shows Python's icon in the taskbar."""
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:
        pass


def load_window_icon():
    try:
        return pygame.image.load_sized_svg(ICON_SVG, (64, 64))
    except Exception:
        return None  # icon missing or unreadable: keep the default


class App:
    def __init__(self, import_path=None):
        set_taskbar_identity()
        pygame.init()
        pygame.joystick.init()
        icon = load_window_icon()
        if icon is not None:
            pygame.display.set_icon(icon)  # title bar + taskbar
        self.screen = pygame.display.set_mode((1400, 880), pygame.RESIZABLE)
        pygame.display.set_caption("Joystick Mapper")
        # Segoe UI (Windows' own UI font) for readability, Semibold for headings
        self.font = load_font(("segoeui.ttf",), 16)
        self.small = load_font(("segoeui.ttf",), 14)
        self.big = load_font(("seguisb.ttf", "segoeui.ttf"), 19)
        self.bold = load_font(("seguisb.ttf", "segoeui.ttf"), 16)
        self._text_cache = {}
        self._fit_cache = {}
        self.dirty = False
        self.confirm_quit = False
        try:
            self.cfg = load_config()
            self.status = "Loaded mapper_config.json" if os.path.exists(CONFIG_PATH) else \
                "No config yet - map some inputs, then Save"
        except Exception as e:
            self.cfg = default_config()
            self.status = f"Could not read mapper_config.json: {e}"
        self.inputs = Inputs(self.cfg)
        self.out = VJoyOutput()
        self.xout = XboxOutput()
        ids = self.out.available_ids()
        self.kind = "vjoy"  # which output tab is shown: "vjoy" or "xbox"
        self.vid = 1 if (1 in ids or not ids) else ids[0]
        self.xbox_outputs = {}
        self.selected = None
        self.btn_target = 1
        self.track = {}
        self.last_key = None
        self.scroll = {"l": 0, "r": 0}
        self.max_scroll = {"l": 0, "r": 0}
        self.hits = []
        self.rhits = []      # right-click targets (axis rows -> context menu)
        self.menu = None     # open context menu: {"pos": (x, y), "items": [(label, fn, enabled)]}
        self.calib = None    # open calibration dialog state, see open_calibration()
        self.outputs = {}
        self.minimized = False
        if import_path:
            self.do_import(import_path)

    # ------------------------------------------------------------ helpers
    def size(self):
        return self.screen.get_size()

    def left_w(self):
        return max(520, int(self.size()[0] * 0.52))

    def dev_name(self, dev_id):
        return dev_id

    def describe(self, src):
        dev = self.inputs.devices.get(src["dev"])
        kind, i = src["kind"], src["index"]
        if kind == "axis":
            label = dev.axis_label(i) if dev else f"Axis {i + 1}"
        elif kind == "button":
            label = f"button {i + 1}"
        elif kind == "hat":
            label = f"hat {i + 1}"
        else:
            label = f"hat {i + 1} {HAT_ARROWS[src['dir']]}"
        return f"{src['dev']} - {label}"

    def mapped_to(self):
        """input key -> list of 'v1 X' / 'xb1 LT' style labels."""
        out = {}
        for kind, tid, o in all_outputs(self.cfg):
            p = f"v{tid}" if kind == "vjoy" else f"xb{tid}"
            for a, srcs in o["axes"].items():
                lab = AXIS_LABELS[a] if kind == "vjoy" else XBOX_AXIS_LABELS[a]
                for s in srcs:
                    half = {"pos": "+", "neg": "-"}.get(s.get("out_half"), "")
                    out.setdefault(input_key(s), []).append(f"{p} {lab}{half}")
            for n, srcs in o["buttons"].items():
                for s in srcs:
                    out.setdefault(input_key(s), []).append(f"{p} B{n}" if kind == "vjoy" else f"{p} {n}")
            for n, srcs in o["povs"].items():
                for s in srcs:
                    out.setdefault(input_key(s), []).append(f"{p} POV{n}" if kind == "vjoy" else f"{p} D-pad")
        return out

    def target_name(self):
        return f"vJoy {self.vid}" if self.kind == "vjoy" else f"Xbox {self.vid}"

    def target_out(self):
        return vjoy_out(self.cfg, self.vid) if self.kind == "vjoy" else xbox_out(self.cfg, self.vid)

    def vinfo(self):
        return self.out.info(self.vid) if self.kind == "vjoy" else None

    def used_buttons(self, vid):
        return {int(n) for n, s in vjoy_out(self.cfg, vid)["buttons"].items() if s}

    def next_free_button(self, vid, start=1):
        used = self.used_buttons(vid)
        n = max(1, start)
        while n in used:
            n += 1
        return n

    def changed(self, msg):
        self.dirty = True
        self.confirm_quit = False
        self.status = msg + "  (not saved yet)"

    def touch(self, key, active, now):
        """Track activity for glow + 'last used'. active: float for axes, bool for buttons."""
        t = self.track.get(key)
        if isinstance(active, bool):
            if t is None:
                t = self.track[key] = [False, -1e9]
            if active:
                if not t[0]:
                    self.last_key = key
                t[1] = now
            t[0] = active
            return t[1]
        if t is None:
            self.track[key] = [active, -1e9]
            return -1e9
        if abs(active - t[0]) > MOVE_THRESHOLD:
            t[0] = active
            t[1] = now
            self.last_key = key
        return t[1]

    # ------------------------------------------------------------ actions
    def select(self, src):
        self.selected = src
        if src["kind"] in ("button", "hatdir") and self.kind == "vjoy":
            self.btn_target = self.next_free_button(self.vid)

    def add_axis(self, axis):
        s = self.selected
        srcs = self.target_out()["axes"].setdefault(axis, [])
        if any(input_key(x) == input_key(s) for x in srcs):
            self.status = "Already mapped there"
            return
        src = {"dev": s["dev"], "kind": "axis", "index": s["index"], "invert": False, "deadzone": 0.0}
        if self.kind == "xbox" and axis in XBOX_TRIGGERS:
            src["range"] = "full"
        srcs.append(src)
        label = AXIS_LABELS[axis] if self.kind == "vjoy" else XBOX_AXIS_LABELS[axis]
        self.changed(f"{self.describe(s)} -> {self.target_name()} {label}")

    def add_xbox_button(self, name):
        s = self.selected
        src = {"dev": s["dev"], "kind": s["kind"], "index": s["index"]}
        if s["kind"] == "hatdir":
            src["dir"] = s["dir"]
        srcs = self.target_out()["buttons"].setdefault(name, [])
        if any(input_key(x) == input_key(src) for x in srcs):
            self.status = "Already mapped there"
            return
        srcs.append(src)
        self.changed(f"{self.describe(src)} -> {self.target_name()} {name}")

    def add_dpad(self):
        s = self.selected
        srcs = self.target_out()["povs"].setdefault("dpad", [])
        src = {"dev": s["dev"], "kind": "hat", "index": s["index"]}
        if any(input_key(x) == input_key(src) for x in srcs):
            self.status = "Already mapped there"
            return
        srcs.append(src)
        self.changed(f"{self.describe(src)} -> {self.target_name()} D-pad")

    def cycle_out_half(self, src):
        cur = src.get("out_half")
        nxt = OUT_HALVES[(OUT_HALVES.index(cur) + 1) % len(OUT_HALVES)] if cur in OUT_HALVES else None
        if nxt is None:
            src.pop("out_half", None)
        else:
            src["out_half"] = nxt
        self.changed(OUT_HALF_LABELS[nxt])

    def cycle_range(self, src):
        cur = src.get("range", "full")
        nxt = IN_RANGES[(IN_RANGES.index(cur) + 1) % len(IN_RANGES)] if cur in IN_RANGES else "full"
        if nxt == "full":
            src.pop("range", None)
        else:
            src["range"] = nxt
        self.changed(IN_RANGE_LABELS[nxt])

    def add_button(self):
        s = self.selected
        src = {"dev": s["dev"], "kind": s["kind"], "index": s["index"]}
        if s["kind"] == "hatdir":
            src["dir"] = s["dir"]
        srcs = vjoy_out(self.cfg, self.vid)["buttons"].setdefault(str(self.btn_target), [])
        if any(input_key(x) == input_key(src) for x in srcs):
            self.status = "Already mapped there"
            return
        srcs.append(src)
        self.changed(f"{self.describe(src)} -> vJoy {self.vid} button {self.btn_target}")
        self.btn_target = self.next_free_button(self.vid, self.btn_target)

    def add_pov(self, n):
        s = self.selected
        srcs = vjoy_out(self.cfg, self.vid)["povs"].setdefault(str(n), [])
        src = {"dev": s["dev"], "kind": "hat", "index": s["index"]}
        if any(input_key(x) == input_key(src) for x in srcs):
            self.status = "Already mapped there"
            return
        srcs.append(src)
        self.changed(f"{self.describe(src)} -> vJoy {self.vid} POV {n}")

    def map_all_buttons(self, dev):
        if self.kind == "xbox":
            return self.map_all_xbox(dev)
        out = vjoy_out(self.cfg, self.vid)
        already = {input_key(s) for srcs in out["buttons"].values() for s in srcs}
        info = self.vinfo()
        limit = info["buttons"] if info else 128
        n, added = 1, 0
        for i in range(dev.num_buttons):
            src = {"dev": dev.id, "kind": "button", "index": i}
            if input_key(src) in already:
                continue
            n = self.next_free_button(self.vid, n)
            if n > limit:
                self.status = f"vJoy {self.vid} has only {limit} buttons - add more in Configure vJoy"
                break
            out["buttons"][str(n)] = [src]
            added += 1
        povs_used = {int(k) for k, v in out["povs"].items() if v}
        p = 1
        for h in range(dev.num_hats):
            src = {"dev": dev.id, "kind": "hat", "index": h}
            if any(input_key(src) == input_key(s) for srcs in out["povs"].values() for s in srcs):
                continue
            while p in povs_used:
                p += 1
            if info and p > info["povs"]:
                break
            out["povs"][str(p)] = [src]
            povs_used.add(p)
            added += 1
        if added:
            self.changed(f"Mapped {added} buttons/hats of {dev.id} to vJoy {self.vid}")

    def map_all_xbox(self, dev):
        out = xbox_out(self.cfg, self.vid)
        order = ["A", "B", "X", "Y", "LB", "RB", "BACK", "START", "LS", "RS"]
        already = {input_key(s) for srcs in out["buttons"].values() for s in srcs}
        free = [n for n in order if not out["buttons"].get(n)]
        added = 0
        for i in range(dev.num_buttons):
            src = {"dev": dev.id, "kind": "button", "index": i}
            if input_key(src) in already:
                continue
            if not free:
                self.status = "Xbox pad has no free buttons left"
                break
            out["buttons"][free.pop(0)] = [src]
            added += 1
        if dev.num_hats and not out["povs"].get("dpad"):
            out["povs"]["dpad"] = [{"dev": dev.id, "kind": "hat", "index": 0}]
            added += 1
        if added:
            self.changed(f"Mapped {added} buttons/hats of {dev.id} to {self.target_name()}")

    def remove(self, section, key, i):
        out = self.target_out()
        srcs = out[section][key]
        srcs.pop(i)
        if not srcs:
            del out[section][key]
        self.changed("Removed mapping")

    def toggle_invert(self, src):
        src["invert"] = not src.get("invert", False)
        self.changed("Invert " + ("on" if src["invert"] else "off"))

    def cycle_curve(self, src):
        names = [n for n, _ in PRESET_CURVES]
        cur = curve_label(src.get("curve"))
        nxt = names[(names.index(cur) + 1) % len(names)] if cur in names else "Linear"
        if nxt == "Linear":
            src.pop("curve", None)
        else:
            src["curve"] = {"preset": nxt}
        self.changed(f"Curve: {nxt}")

    def cycle_deadzone(self, src):
        cur = src.get("deadzone", 0.0)
        nxt = next((d for d in DEADZONES if d > cur + 1e-9), DEADZONES[0])
        src["deadzone"] = nxt
        self.changed(f"Deadzone: {int(nxt * 100)}%")

    # ------------------------------------------------------------ deleting a whole device's configuration
    def output_mapping_count(self, kind, tid):
        out = self.cfg.get(kind, {}).get(str(tid), {})
        return sum(len(srcs) for sec in ("axes", "buttons", "povs") for srcs in out.get(sec, {}).values())

    def input_mapping_count(self, dev_id):
        return sum(1 for _, _, out in all_outputs(self.cfg) for sec in ("axes", "buttons", "povs")
                   for srcs in out[sec].values() for s in srcs if s["dev"] == dev_id)

    def open_output_menu(self, kind, tid, pos):
        name = f"vJoy {tid}" if kind == "vjoy" else f"Xbox {tid}"
        n = self.output_mapping_count(kind, tid)
        has_cfg = str(tid) in self.cfg.get(kind, {})
        self.menu = {"pos": pos, "title": name, "items": [
            ("Open", lambda: self.set_vid(tid, kind), True),
            ("Enable" if self.is_disabled(kind, tid) else "Disable",
             lambda: (self.set_vid(tid, kind), self.toggle_target_enabled()), True),
            (f"Delete configuration ({n})...", lambda: self.confirm(
                pos, f"Delete all {n} mappings of {name}?", lambda: self.delete_output(kind, tid)), has_cfg),
        ]}

    def open_input_menu(self, dev_id, pos):
        n = self.input_mapping_count(dev_id)
        has_cal = bool(self.cfg.get("calibration", {}).get(dev_id))
        self.menu = {"pos": pos, "title": dev_id, "items": [
            (f"Delete configuration ({n})...", lambda: self.confirm(
                pos, f"Remove all {n} mappings and the calibration of {dev_id}?",
                lambda: self.delete_input(dev_id)), n > 0 or has_cal),
        ]}

    def confirm(self, pos, question, fn):
        self.menu = {"pos": pos, "title": question, "items": [("Delete", fn, True), ("Cancel", lambda: None, True)]}

    def delete_output(self, kind, tid):
        self.cfg.get(kind, {}).pop(str(tid), None)
        name = f"vJoy {tid}" if kind == "vjoy" else f"Xbox {tid}"
        self.changed(f"Deleted the configuration of {name}")

    def delete_input(self, dev_id):
        removed = 0
        for _, _, out in all_outputs(self.cfg):
            for sec in ("axes", "buttons", "povs"):
                for key in list(out[sec]):
                    keep = [s for s in out[sec][key] if s["dev"] != dev_id]
                    removed += len(out[sec][key]) - len(keep)
                    if keep:
                        out[sec][key] = keep
                    else:
                        del out[sec][key]
        had_cal = self.cfg.get("calibration", {}).pop(dev_id, None) is not None
        if self.selected and self.selected["dev"] == dev_id:
            self.selected = None
        self.changed(f"Removed {removed} mapping{'' if removed == 1 else 's'}" +(" and the calibration" if had_cal else "") + f" of {dev_id}")

    # ------------------------------------------------------------ context menu + calibration
    def open_axis_menu(self, src, pos):
        cal = self.inputs.calibration(src["dev"], src["index"])
        self.menu = {"pos": pos, "items": [
            ("Select", lambda: self.select(src), True),
            ("Calibrate...", lambda: self.open_calibration(src), True),
            ("Reset calibration", lambda: self.reset_calibration(src), cal is not None),
        ]}

    def reset_calibration(self, src):
        dev_cal = self.cfg.get("calibration", {}).get(src["dev"], {})
        dev_cal.pop(str(src["index"]), None)
        if not dev_cal:
            self.cfg.get("calibration", {}).pop(src["dev"], None)
        self.changed(f"Calibration removed: {self.describe(src)}")

    def open_calibration(self, src):
        dev = self.inputs.devices.get(src["dev"])
        if dev is None or not dev.connected:
            self.status = "Device not connected"
            return
        v = dev.raw_axis(src["index"])
        centered = abs(v) < 0.8  # resting near an end: probably a throttle or slider
        self.calib = {"src": src, "min": v, "max": v, "center": v if centered else None,
                      "centered": centered, "msg": ""}

    def update_calibration(self):
        c = self.calib
        dev = self.inputs.devices.get(c["src"]["dev"]) if c else None
        if dev is None or not dev.connected:
            return None
        v = dev.raw_axis(c["src"]["index"])
        c["min"] = min(c["min"], v)
        c["max"] = max(c["max"], v)
        return v

    def calib_set_center(self):
        v = self.update_calibration()
        if v is not None:
            self.calib["center"] = v
            self.calib["centered"] = True
            self.calib["msg"] = ""

    def calib_toggle_center(self):
        c = self.calib
        c["centered"] = not c["centered"]
        if c["centered"] and c["center"] is None:
            c["center"] = (c["min"] + c["max"]) / 2
        c["msg"] = ""

    def calib_restart(self):
        src = self.calib["src"]
        centered = self.calib["centered"]
        self.open_calibration(src)
        if self.calib:
            self.calib["centered"] = centered
            if not centered:
                self.calib["center"] = None

    def calib_values(self):
        """The calibration the dialog would save, or (None, reason)."""
        c = self.calib
        lo, hi = c["min"], c["max"]
        if hi - lo < 0.2:
            return None, "Move the axis all the way to both ends first."
        cal = {"min": round(lo, 4), "max": round(hi, 4)}
        if c["centered"]:
            ctr = c["center"]
            margin = (hi - lo) * 0.1
            if ctr is None or not (lo + margin < ctr < hi - margin):
                return None, "The center is too close to an end - let go of the axis and click Set center."
            cal["center"] = round(ctr, 4)
        return cal, ""

    def calib_apply(self):
        cal, why = self.calib_values()
        if cal is None:
            self.calib["msg"] = why
            return
        src = self.calib["src"]
        self.cfg.setdefault("calibration", {}).setdefault(src["dev"], {})[str(src["index"])] = cal
        self.calib = None
        self.changed(f"Calibrated {self.describe(src)}")

    def calib_cancel(self):
        self.calib = None

    def save(self):
        try:
            save_config(self.cfg)
            self.dirty = False
            self.status = "Saved. A running mapper_run.py picks it up automatically."
        except OSError as e:
            self.status = f"Save failed: {e}"

    def is_disabled(self, kind, tid):
        return bool(self.cfg.get(kind, {}).get(str(tid), {}).get("disabled"))

    def toggle_target_enabled(self):
        out = self.target_out()
        if out.get("disabled"):
            out.pop("disabled")
            self.changed(f"{self.target_name()} enabled")
        else:
            out["disabled"] = True
            self.changed(f"{self.target_name()} disabled - its mappings are kept but nothing is sent")

    def toggle_output(self):
        on = not self.out.enabled
        self.out.set_enabled(on)
        self.xout.set_enabled(on)
        self.status = "Output on - this window feeds vJoy and the Xbox pads" if on else \
            "Output off - vJoy and Xbox pads released (use this while mapper_run.py runs)"

    def pick_file(self):
        try:
            import tkinter as tk
            from tkinter import filedialog
            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            path = filedialog.askopenfilename(title="Choose a Joystick Gremlin profile",
                                              filetypes=[("Gremlin profile", "*.xml"), ("All files", "*.*")])
            root.destroy()
            return path or None
        except Exception as e:
            self.status = f"No file dialog ({e}). Use: python mapper_ui.py --import file.xml"
            return None

    def do_import(self, path=None):
        path = path or self.pick_file()
        if not path:
            return
        try:
            count, skipped = import_profile(path, self.cfg)
        except Exception as e:
            self.status = f"Import failed: {e}"
            return
        for s in skipped:
            print("Import skipped:", s)
        msg = f"Imported {count} mappings from {os.path.basename(path)}"
        if skipped:
            msg += f" ({len(skipped)} things skipped - see console)"
        self.changed(msg)

    # ------------------------------------------------------------ drawing helpers
    def rendered(self, font, s, color):
        """Text surfaces are cached: most labels are the same every frame, and rendering is the slow part."""
        key = (id(font), s, color)
        surf = self._text_cache.get(key)
        if surf is None:
            if len(self._text_cache) > 4000:
                self._text_cache.clear()
            surf = self._text_cache[key] = font.render(s, True, color)
        return surf

    def text(self, s, pos, font=None, color=TEXT, max_w=None):
        font = font or self.font
        if max_w is not None:
            key = (id(font), s, max_w)
            short = self._fit_cache.get(key)
            if short is None:
                short = s
                if font.size(short)[0] > max_w:
                    while short and font.size(short + "...")[0] > max_w:
                        short = short[:-1]
                    short += "..."
                if len(self._fit_cache) > 4000:
                    self._fit_cache.clear()
                self._fit_cache[key] = short
            s = short
        surf = self.rendered(font, s, color)
        self.screen.blit(surf, pos)
        return surf.get_width()

    def is_selected(self, src):
        return self.selected is not None and input_key(src) == input_key(self.selected)

    def source_label(self, src, rect, prefix, tx, max_w, dy=4):
        """Name of one mapped input on the right; teal and highlighted if it is the selected input."""
        color = TEXT
        if self.is_selected(src):
            chamfer(self.screen, SELECT_BG, rect, border_radius=3)
            pygame.draw.rect(self.screen, SELECT, pygame.Rect(rect.x, rect.y + 3, 3, rect.h - 6))
            add_glow(self.screen, rect, SELECT, 0.10)
            color = SELECT
        self.text(prefix + self.describe(src), (tx, rect.y + dy), self.small, color, max_w=max_w)

    def section(self, title, x0, w, y):
        """Section heading: orange caps with a thin rule to the right edge."""
        tw = self.text(title.upper(), (x0, y), self.big, ACCENT)
        pygame.draw.line(self.screen, CARD_EDGE, (x0 + tw + 12, y + 12), (x0 + w, y + 12))

    def button(self, rect, label, on_click, enabled=True, active=False, clip=None, color=None):
        bg = color or (BUTTON_ACTIVE if active else (BUTTON if enabled else DISABLED))
        chamfer(self.screen, bg, rect, border_radius=4)
        if active and not color:
            chamfer(self.screen, ACCENT, rect, 1, border_radius=4)
            add_glow(self.screen, rect, ACCENT, 0.22)
        if color == SELECT_BTN and enabled:
            chamfer(self.screen, SELECT, rect, 1, border_radius=4)
            add_glow(self.screen, rect, SELECT, 0.2)
        surf = self.rendered(self.small, label, TEXT if enabled else DIM)
        self.screen.blit(surf, surf.get_rect(center=rect.center))
        if enabled:
            r = rect.clip(clip) if clip else rect
            if r.w > 0 and r.h > 0:
                self.hits.append((r, on_click))

    def click_area(self, rect, fn, clip):
        r = rect.clip(clip)
        if r.w > 0 and r.h > 0:
            self.hits.append((r, fn))

    # ------------------------------------------------------------ left: inputs
    def draw_inputs(self, now):
        s = self.screen
        lw, H = self.left_w(), self.size()[1]
        pygame.draw.rect(s, PANEL, (0, 0, lw, H))
        top = 6
        area = pygame.Rect(0, top, lw, H - top)
        s.set_clip(area)
        y = top + 4 - self.scroll["l"]
        mapped = self.mapped_to()
        sel = input_key(self.selected) if self.selected else None

        for dev in self.inputs.ordered():
            title = dev.id if dev.connected else f"{dev.id}  ({dev.error})"
            self.text(title, (16, y + 3), self.bold, ACCENT if dev.connected else WARN, max_w=lw - 260)
            head = pygame.Rect(10, y, lw - 250, ROW_H).clip(area)
            if head.w > 0 and head.h > 0:
                self.rhits.append((head, lambda pos, d=dev.id: self.open_input_menu(d, pos)))
            if dev.connected and (dev.num_buttons or dev.num_hats):
                self.button(pygame.Rect(lw - 236, y + 2, 220, 24), f"Map all buttons -> {self.target_name()}",
                            lambda d=dev: self.map_all_buttons(d), clip=area)
            y += ROW_H + 2
            if not dev.connected:
                y += 6
                continue

            for i in range(dev.num_axes):
                v = self.inputs.axis(dev, i)
                src = {"dev": dev.id, "kind": "axis", "index": i}
                key = input_key(src)
                age = now - self.touch(key, v, now)
                glow = max(0.0, 1 - age / GLOW)
                row = pygame.Rect(10, y, lw - 20, ROW_H - 3)
                chamfer(s, blend(ROW, HOT_BG, glow), row, border_radius=3)
                if key == sel:
                    brackets(s, SELECT, row.inflate(4, 2))
                    add_glow(s, row, SELECT, 0.16)
                self.text(dev.axis_label(i), (row.x + 10, row.y + 4), self.small, max_w=56)
                if self.inputs.calibration(dev.id, i):
                    self.text("cal", (row.x + 66, row.y + 4), self.small, ACCENT)
                bar = pygame.Rect(row.x + 96, row.y + 8, row.w - 330, row.h - 16)
                draw_bar(s, bar, v, HOT if glow > 0 else (SELECT if key == sel else ACCENT))
                self.text(f"{v:+.2f}", (bar.right + 10, row.y + 4), self.small, DIM)
                if key in mapped:
                    self.text(", ".join(mapped[key]), (bar.right + 62, row.y + 4), self.small, TEXT,
                              max_w=row.right - bar.right - 70)
                self.click_area(row, lambda s_=src: self.select(s_), area)
                r = row.clip(area)
                if r.w > 0 and r.h > 0:
                    self.rhits.append((r, lambda pos, s_=src: self.open_axis_menu(s_, pos)))
                y += ROW_H

            cells = [({"dev": dev.id, "kind": "button", "index": i}, str(i + 1), 40) for i in range(dev.num_buttons)]
            for h in range(dev.num_hats):
                cells.append(({"dev": dev.id, "kind": "hat", "index": h}, f"Hat {h + 1}", 56))
                for d in HAT_DIRS:
                    cells.append(({"dev": dev.id, "kind": "hatdir", "index": h, "dir": d},
                                  f"{h + 1}{HAT_ARROWS[d]}", 40))
            x = 10
            if cells:
                y += 2
            for src, label, w in cells:
                if x + w > lw - 10:
                    x = 10
                    y += 30
                key = input_key(src)
                if src["kind"] == "hat":
                    hv = dev.hat(src["index"])
                    active = hv != (0, 0)
                else:
                    active = bool(self.inputs.read(src))
                age = now - self.touch(key, active, now)
                rect = pygame.Rect(x, y, w, 26)
                if active:
                    bg = HOT
                elif key in mapped:
                    bg = blend(MAPPED_BG, HOT_BG, max(0.0, 1 - age / GLOW))
                else:
                    bg = blend(ROW, HOT_BG, max(0.0, 1 - age / GLOW))
                chamfer(s, bg, rect, border_radius=3)
                if active:
                    add_glow(s, rect, HOT, 0.45)
                if key == sel:
                    brackets(s, SELECT, rect.inflate(4, 4), n=6)
                    add_glow(s, rect, SELECT, 0.25)
                surf = self.rendered(self.small, label, BG if active else TEXT)
                s.blit(surf, surf.get_rect(center=rect.center))
                self.click_area(rect, lambda s_=src: self.select(s_), area)
                x += w + 4
            if cells:
                y += 30
            y += 12

        # devices that still have mappings or a calibration but are not plugged in
        shown = {d.id for d in self.inputs.ordered()}
        gone = sorted((set(self.inputs.missing_devices(self.cfg)) | set(self.cfg.get("calibration", {}))) - shown)
        for dev_id in gone:
            n = self.input_mapping_count(dev_id)
            self.text(f"{dev_id}  (not connected, {n} mapping{'' if n == 1 else 's'} - right-click to delete)",
                      (16, y + 4),
                      self.font, WARN, max_w=lw - 30)
            head = pygame.Rect(10, y, lw - 20, ROW_H).clip(area)
            if head.w > 0 and head.h > 0:
                self.rhits.append((head, lambda pos, d=dev_id: self.open_input_menu(d, pos)))
            y += ROW_H + 8

        self.max_scroll["l"] = max(0, y + self.scroll["l"] - H + 10)
        self.scroll["l"] = min(self.scroll["l"], self.max_scroll["l"])
        s.set_clip(None)
        pygame.draw.line(s, CARD_EDGE, (lw - 1, 0), (lw - 1, H))  # divider between inputs and outputs

    # ------------------------------------------------------------ right: vJoy
    def draw_outputs(self, now):
        s = self.screen
        W, H = self.size()
        x0 = self.left_w() + 16
        w = W - x0 - 16
        y = 10

        # tabs: vJoy devices, then virtual Xbox pads
        ids = self.out.available_ids()
        vjoy_ids = sorted(set(ids) | {int(v) for v in self.cfg["vjoy"]} | ({self.vid} if self.kind == "vjoy" else set()))
        xbox_ids = sorted({int(v) for v in self.cfg.get("xbox", {})} | {1} |
                          ({self.vid} if self.kind == "xbox" else set()))
        if len(xbox_ids) < MAX_XBOX:
            xbox_ids.append(max(xbox_ids) + 1)  # one spare tab to add another pad
        tabs = [("vjoy", v, f"vJoy {v}", self.out.status(v)[0]) for v in vjoy_ids] + \
               [("xbox", p, f"Xbox {p}", self.xout.status(p)[0]) for p in xbox_ids]
        tx = x0
        for kind, tid, label, state in tabs:
            r = pygame.Rect(tx, y, 80, 30)
            if r.right > x0 + w - 140:
                break
            off = self.is_disabled(kind, tid)
            active = (kind, tid) == (self.kind, self.vid)
            self.button(r, label, lambda k=kind, t=tid: self.set_vid(t, k), active=active,
                        color=DISABLED if off and not active else None)
            self.rhits.append((r, lambda pos, k=kind, t=tid: self.open_output_menu(k, t, pos)))
            if off:  # hollow dot: switched off for this output
                pygame.draw.circle(s, DIM, (r.right - 9, r.y + 8), 4, 1)
            else:
                pygame.draw.circle(s, {"ok": GOOD, "error": WARN}.get(state, DIM), (r.right - 9, r.y + 8), 4)
            tx += 86
        self.button(pygame.Rect(x0 + w - 130, y, 130, 30), "Output: ON" if self.out.enabled else "Output: OFF",
                    self.toggle_output, color=(36, 80, 46) if self.out.enabled else (92, 42, 38))
        y += 38
        off = self.is_disabled(self.kind, self.vid)
        self.button(pygame.Rect(x0 + w - 170, y - 3, 170, 24),
                    f"{self.target_name()}: " + ("disabled" if off else "enabled"), self.toggle_target_enabled,
                    color=(92, 42, 38) if off else None)
        if self.kind == "xbox":
            state, msg = self.xout.status(self.vid)
            self.text(f"Xbox {self.vid} (XInput): {msg}   |   2 sticks, 2 triggers, 10 buttons, D-pad", (x0, y),
                      self.small, {"ok": GOOD, "error": WARN}.get(state, DIM), max_w=w - 180)
            self.draw_xbox_body(now, x0, w, y + 28)
            return
        info = self.vinfo()
        state, msg = self.out.status(self.vid)
        if info:
            desc = f"{len(info['axes'])} axes, {info['buttons']} buttons, {info['povs']} POV hats"
        else:
            desc = "not enabled in Configure vJoy"
        self.text(f"vJoy {self.vid}: {msg}   |   {desc}", (x0, y), self.small,
                  {"ok": GOOD, "error": WARN}.get(state, DIM), max_w=w - 180)
        self.draw_vjoy_body(now, x0, w, y + 28)

    def draw_vjoy_body(self, now, x0, w, y):
        s = self.screen
        W, H = self.size()
        info = self.vinfo()

        # selected input
        sel_h = 96 if self.selected and self.selected["kind"] in ("button", "hatdir") else 60
        chamfer(s, PANEL, (x0 - 6, y - 4, w + 12, sel_h), border_radius=6)
        if self.selected is None:
            self.text("Select an input on the left.", (x0 + 4, y + 4), self.font, DIM)
        else:
            sel = self.selected
            self.text("Selected:  " + self.describe(sel), (x0 + 4, y + 2), self.font, SELECT, max_w=w - 8)
            yy = y + 30
            if sel["kind"] == "axis":
                self.text("Click  + Add  next to an output axis below (inputs on one axis are added together).",
                          (x0 + 4, yy), self.small, DIM, max_w=w)
            elif sel["kind"] == "hat":
                self.text("Click  + Add  next to a POV hat below.", (x0 + 4, yy), self.small, DIM, max_w=w)
            elif sel["kind"] in ("button", "hatdir"):
                self.text(f"Map to vJoy {self.vid} button:", (x0 + 4, yy + 26), self.small, DIM)
                bx = x0 + 180
                self.button(pygame.Rect(bx, yy + 22, 30, 28), "-",
                            lambda: setattr(self, "btn_target", max(1, self.btn_target - 1)))
                limit = info["buttons"] if info else 128
                over = self.btn_target > limit
                self.text(str(self.btn_target), (bx + 44, yy + 26), self.font, WARN if over else TEXT)
                self.button(pygame.Rect(bx + 80, yy + 22, 30, 28), "+",
                            lambda: setattr(self, "btn_target", self.btn_target + 1))
                self.button(pygame.Rect(bx + 120, yy + 22, 90, 28), "Map", self.add_button, enabled=not over,
                            color=None if over else SELECT_BTN)
                used = self.btn_target in self.used_buttons(self.vid)
                note = f"vJoy {self.vid} has only {limit} buttons" if over else \
                    ("already used - both will press it" if used else "free")
                self.text(note, (bx + 222, yy + 26), self.small, WARN if (over or used) else DIM)
        y += sel_h + 8

        # mapping list
        bottom = H - 64
        area = pygame.Rect(x0 - 6, y, w + 12, bottom - y - 6)
        s.set_clip(area)
        yy = y - self.scroll["r"]
        out = vjoy_out(self.cfg, self.vid) if str(self.vid) in self.cfg["vjoy"] else \
            {"axes": {}, "buttons": {}, "povs": {}}
        live = self.outputs.get(self.vid, {"axes": {}, "buttons": {}, "povs": {}})

        def heading(t, yy):
            self.section(t, x0, w, yy)
            return yy + 38

        yy = heading(f"Axes on vJoy {self.vid}", yy)
        shown = [a for a in VJOY_AXES if info is None or a in info["axes"] or out["axes"].get(a)]
        for a in shown:
            srcs = out["axes"].get(a, [])
            missing = info is not None and a not in info["axes"]
            cx, cw = self.output_card(x0, w, yy, len(srcs), 58, srcs, area)
            yy = self.output_row(AXIS_LABELS[a], live["axes"].get(a, 0.0), srcs, "axis",
                                 lambda a=a: self.add_axis(a), cx, cw, yy, area, missing=missing)
            for i, src in enumerate(srcs):
                self.card_separator(cx, cw, yy)
                yy = self.axis_source_rows(src, cx, cw, yy, area, lambda a=a, i=i: self.remove("axes", a, i))
            yy += 14

        yy = heading("POV hats", yy + 6)
        n_povs = info["povs"] if info else 4
        pov_ids = sorted(set(range(1, n_povs + 1)) | {int(k) for k, v in out["povs"].items() if v})
        if not pov_ids:
            self.text("this vJoy has no POV hats - map hat directions to buttons instead", (x0, yy),
                      self.small, DIM, max_w=w)
            yy += 24
        for n in pov_ids:
            srcs = out["povs"].get(str(n), [])
            val = live["povs"].get(n, -1)
            cx, cw = self.output_card(x0, w, yy, len(srcs), 28, srcs, area)
            yy = self.output_row(f"POV {n}", val, srcs, "hat", lambda n=n: self.add_pov(n), cx, cw, yy, area,
                                 pov=True, missing=n > n_povs)
            for i, src in enumerate(srcs):
                self.card_separator(cx, cw, yy)
                self.source_label(src, pygame.Rect(cx + 4, yy - 2, cw - 80, 26), "+ ", cx + 16, cw - 100)
                self.button(pygame.Rect(cx + cw - 70, yy, 70, 22), "Remove",
                            lambda k=str(n), i=i: self.remove("povs", k, i), clip=area)
                yy += 28
            yy += 14

        yy = heading("Buttons", yy + 6)
        buttons = sorted(((int(k), v) for k, v in out["buttons"].items() if v))
        if not buttons:
            self.text("none", (x0, yy), self.small, DIM)
            yy += 24
        limit = info["buttons"] if info else 128
        for n, srcs in buttons:
            on = live["buttons"].get(n, False)
            for i, src in enumerate(srcs):
                r = pygame.Rect(x0, yy, 46, 24)
                chamfer(s, HOT if on else (WARN if n > limit else ROW), r, border_radius=3)
                if on:
                    add_glow(s, r, HOT, 0.45)
                lab = self.rendered(self.small, f"B{n}", BG if on else TEXT)
                s.blit(lab, lab.get_rect(center=r.center))
                self.source_label(src, pygame.Rect(x0 + 50, yy, w - 128, 24), "<-  ", x0 + 56, w - 140, dy=3)
                self.button(pygame.Rect(x0 + w - 70, yy, 70, 24), "Remove",
                            lambda k=str(n), i=i: self.remove("buttons", k, i), clip=area)
                yy += 28

        self.max_scroll["r"] = max(0, yy + self.scroll["r"] - area.bottom + 10)
        self.scroll["r"] = min(self.scroll["r"], self.max_scroll["r"])
        s.set_clip(None)

        self.draw_bottom(x0, w)

    def draw_bottom(self, x0, w):
        H = self.size()[1]
        self.button(pygame.Rect(x0, H - 52, 110, 36), "Save", self.save, active=self.dirty)
        self.button(pygame.Rect(x0 + 120, H - 52, 200, 36), "Import Gremlin profile...", self.do_import)
        self.text(self.status, (x0 + 334, H - 44), self.small, HOT if self.dirty else DIM, max_w=w - 334)

    def output_card(self, x0, w, yy, n_srcs, src_h, srcs, area):
        """Draws the box that groups one output with all its inputs. Returns (content x, content w)."""
        h = 36 + n_srcs * src_h + (2 if n_srcs else 0)
        r = pygame.Rect(x0 - 6, yy - 6, w + 12, h)
        if r.colliderect(area):
            sel = self.selected
            has_sel = sel is not None and any(input_key(x) == input_key(sel) for x in srcs)
            # stripe: blue = selected input is on this output, gray = has inputs, dark = empty
            stripe_color = SELECT if has_sel else (BAR_GRAY if srcs else CARD_EDGE)
            chamfer(self.screen, CARD, r, border_radius=8)
            chamfer(self.screen, SELECT if has_sel else CARD_EDGE, r, 1, border_radius=8)
            c = min(11, r.h // 2)  # the cut corner of the card
            pygame.draw.rect(self.screen, stripe_color, pygame.Rect(r.x, r.y + c, 4, r.h - c))
            pygame.draw.line(self.screen, stripe_color, (r.x, r.y + c), (r.x + c, r.y), 3)
            if has_sel:
                add_glow(self.screen, pygame.Rect(r.x, r.y, 4, r.h), SELECT, 0.5)
        return x0 + 8, w - 14

    def card_separator(self, cx, cw, yy):
        pygame.draw.line(self.screen, CARD_LINE, (cx, yy - 3), (cx + cw, yy - 3))

    def output_row(self, label, v, srcs, accepts, add_fn, x0, w, yy, area, trigger=False, pov=False,
                   missing=False):
        """One output (axis / POV / D-pad): live preview plus '+ Add' for the selected input."""
        s = self.screen
        sel = self.selected
        ok = sel is not None and sel["kind"] == accepts and not missing
        has_sel = sel is not None and any(input_key(x) == input_key(sel) for x in srcs)
        already = ok and has_sel
        # green = this output is really being sent right now (output on, device connected, inputs mapped)
        sending = (self.out if self.kind == "vjoy" else self.xout).status(self.vid)[0] == "ok"
        bar_color = GOOD if (sending and srcs and not missing) else BAR_GRAY
        if ok and not already:  # tint rows the selected input can be added to
            chamfer(s, ADD_TINT, pygame.Rect(x0 - 4, yy - 2, w + 8, 28), border_radius=3)
        self.text(label, (x0, yy + 2), self.font, WARN if missing else (TEXT if srcs else DIM))
        bar = pygame.Rect(x0 + 62, yy + 8, w - 62 - 150, 12)
        if pov:
            direction = "centered" if v < 0 else f"pressed {v / 100:.0f}°"
            self.text(direction, (bar.x, yy + 3), self.small, HOT if v >= 0 else DIM)
        else:
            (draw_bar01 if trigger else draw_bar)(s, bar, v, bar_color)
            self.text(f"{v:+.2f}", (bar.right + 8, yy + 3), self.small, DIM)
        if ok:
            self.button(pygame.Rect(x0 + w - 78, yy, 78, 24), "Added" if already else "+ Add", add_fn,
                        enabled=not already, clip=area, color=None if already else SELECT_BTN)
        elif missing:
            self.text("not on this vJoy", (x0 + w - 110, yy + 3), self.small, WARN)
        return yy + 30

    def axis_source_rows(self, src, x0, w, yy, area, remove_fn, trigger=False):
        """Two rows for one input on an axis: its name, then its settings. Returns the new y."""
        self.source_label(src, pygame.Rect(x0 + 4, yy - 2, w - 80, 26), "+ ", x0 + 16, w - 100)
        self.button(pygame.Rect(x0 + w - 70, yy, 70, 22), "Remove", remove_fn, clip=area)
        yy += 26
        x = x0 + 16
        specs = [
            (74, "Inverted" if src.get("invert") else "Invert", lambda s_=src: self.toggle_invert(s_),
             bool(src.get("invert"))),
            (126, "Curve: " + curve_label(src.get("curve")), lambda s_=src: self.cycle_curve(s_), False),
            (70, f"DZ {int(src.get('deadzone', 0) * 100)}%", lambda s_=src: self.cycle_deadzone(s_), False),
            (92, IN_RANGE_LABELS.get(src.get("range", "full"), "In: full"), lambda s_=src: self.cycle_range(s_),
             src.get("range", "full") != "full"),
        ]
        if not trigger:  # triggers are 0..1 already
            specs.append((100, OUT_HALF_LABELS.get(src.get("out_half"), "Out: full"),
                          lambda s_=src: self.cycle_out_half(s_), src.get("out_half") is not None))
        for bw, label, fn, active in specs:
            self.button(pygame.Rect(x, yy, bw, 24), label, fn, active=active, clip=area)
            x += bw + 6
        return yy + 32

    def draw_xbox_body(self, now, x0, w, y):
        s = self.screen
        H = self.size()[1]
        name = self.target_name()

        # selected input
        sel_h = 136 if self.selected and self.selected["kind"] in ("button", "hatdir") else 60
        chamfer(s, PANEL, (x0 - 6, y - 4, w + 12, sel_h), border_radius=6)
        if self.selected is None:
            self.text("Select an input on the left.", (x0 + 4, y + 4), self.font, DIM)
        else:
            sel = self.selected
            self.text("Selected:  " + self.describe(sel), (x0 + 4, y + 2), self.font, SELECT, max_w=w - 8)
            yy = y + 30
            if sel["kind"] == "axis":
                self.text("Click  + Add  next to a stick axis or trigger below (stick inputs are added together).",
                          (x0 + 4, yy), self.small, DIM, max_w=w)
            elif sel["kind"] == "hat":
                self.text("Click  + Add  at the D-pad below.", (x0 + 4, yy), self.small, DIM, max_w=w)
            elif sel["kind"] in ("button", "hatdir"):
                self.text(f"Map to {name} button:", (x0 + 4, yy), self.small, DIM)
                per_row = 9
                bw = (w - (per_row - 1) * 6) // per_row
                for k, b in enumerate(XBOX_BUTTONS):
                    r = pygame.Rect(x0 + (k % per_row) * (bw + 6), yy + 22 + (k // per_row) * 34, bw, 28)
                    on_it = any(input_key(x) == input_key(sel) for x in self.target_out()["buttons"].get(b, []))
                    self.button(r, b, lambda b=b: self.add_xbox_button(b), active=on_it,
                                color=None if on_it else SELECT_BTN)
        y += sel_h + 8

        # mapping list
        bottom = H - 64
        area = pygame.Rect(x0 - 6, y, w + 12, bottom - y - 6)
        s.set_clip(area)
        yy = y - self.scroll["r"]
        out = self.cfg.get("xbox", {}).get(str(self.vid), {"axes": {}, "buttons": {}, "povs": {}})
        live = self.xbox_outputs.get(self.vid, {"axes": {}, "buttons": {}})

        self.section(f"Sticks and triggers on {name}", x0, w, yy)
        yy += 38
        for a in XBOX_AXES:
            srcs = out["axes"].get(a, [])
            trig = a in XBOX_TRIGGERS
            cx, cw = self.output_card(x0, w, yy, len(srcs), 58, srcs, area)
            yy = self.output_row(XBOX_AXIS_LABELS[a], live["axes"].get(a, 0.0), srcs, "axis",
                                 lambda a=a: self.add_axis(a), cx, cw, yy, area, trigger=trig)
            for i, src in enumerate(srcs):
                self.card_separator(cx, cw, yy)
                yy = self.axis_source_rows(src, cx, cw, yy, area, lambda a=a, i=i: self.remove("axes", a, i),
                                           trigger=trig)
            yy += 14

        self.section("D-pad", x0, w, yy + 6)
        yy += 44
        dpad = out["povs"].get("dpad", [])
        b = live["buttons"]
        dx = (1 if b.get("RIGHT") else 0) - (1 if b.get("LEFT") else 0)
        dy = (1 if b.get("UP") else 0) - (1 if b.get("DOWN") else 0)
        cx, cw = self.output_card(x0, w, yy, len(dpad), 28, dpad, area)
        yy = self.output_row("D-pad", core.hat_to_pov(dx, dy), dpad, "hat", self.add_dpad, cx, cw, yy, area,
                             pov=True)
        for i, src in enumerate(dpad):
            self.card_separator(cx, cw, yy)
            self.source_label(src, pygame.Rect(cx + 4, yy - 2, cw - 80, 26), "+ ", cx + 16, cw - 100)
            self.button(pygame.Rect(cx + cw - 70, yy, 70, 22), "Remove",
                        lambda i=i: self.remove("povs", "dpad", i), clip=area)
            yy += 28
        yy += 10

        self.section("Buttons", x0, w, yy + 6)
        yy += 34
        if not any(out["buttons"].values()):
            self.text("none", (x0, yy), self.small, DIM)
            yy += 24
        for b in XBOX_BUTTONS:
            on = live["buttons"].get(b, False)
            for i, src in enumerate(out["buttons"].get(b, [])):
                r = pygame.Rect(x0, yy, 64, 24)
                chamfer(s, HOT if on else ROW, r, border_radius=3)
                if on:
                    add_glow(s, r, HOT, 0.45)
                lab = self.rendered(self.small, b, BG if on else TEXT)
                s.blit(lab, lab.get_rect(center=r.center))
                self.source_label(src, pygame.Rect(x0 + 68, yy, w - 146, 24), "<-  ", x0 + 74, w - 160, dy=3)
                self.button(pygame.Rect(x0 + w - 70, yy, 70, 24), "Remove",
                            lambda b=b, i=i: self.remove("buttons", b, i), clip=area)
                yy += 28

        self.max_scroll["r"] = max(0, yy + self.scroll["r"] - area.bottom + 10)
        self.scroll["r"] = min(self.scroll["r"], self.max_scroll["r"])
        s.set_clip(None)
        self.draw_bottom(x0, w)

    # ------------------------------------------------------------ overlays (drawn last, catch all clicks)
    def draw_overlay(self):
        if self.calib:
            self.draw_calibration()
        elif self.menu:
            self.draw_menu()

    def draw_menu(self):
        s = self.screen
        W, H = self.size()
        items = self.menu["items"]
        title = self.menu.get("title")
        ih = 28
        th = 26 if title else 0
        widths = [self.small.size(label)[0] for label, _, _ in items] + ([self.small.size(title)[0]] if title else [])
        mw = min(W - 8, max(190, max(widths) + 28))
        mh = th + ih * len(items) + 8
        x = max(4, min(self.menu["pos"][0], W - mw - 4))
        y = max(4, min(self.menu["pos"][1], H - mh - 4))

        def close():
            self.menu = None
        self.hits.append((pygame.Rect(0, 0, W, H), close))  # click anywhere else closes the menu
        box = pygame.Rect(x, y, mw, mh)
        chamfer(s, CARD, box, border_radius=6)
        chamfer(s, CARD_EDGE, box, 1, border_radius=6)
        if title:
            self.text(title, (x + 14, y + 8), self.small, DIM, max_w=mw - 24)
            pygame.draw.line(s, CARD_LINE, (x + 6, y + th + 3), (x + mw - 7, y + th + 3))
        mouse = pygame.mouse.get_pos()
        for n, (label, fn, enabled) in enumerate(items):
            r = pygame.Rect(x + 4, y + 4 + th + n * ih, mw - 8, ih)
            if enabled and r.collidepoint(mouse):
                chamfer(s, BUTTON_ACTIVE, r, border_radius=4)
            self.text(label, (r.x + 10, r.y + 5), self.small,
                      (WARN if label == "Delete" else TEXT) if enabled else DIM)
            if enabled:
                self.hits.append((r, lambda f=fn: (close(), f())))

    def draw_calibration(self):
        s = self.screen
        W, H = self.size()
        c = self.calib
        v = self.update_calibration()
        self.hits.append((pygame.Rect(0, 0, W, H), lambda: None))  # modal: block clicks behind it
        dim = pygame.Surface((W, H), pygame.SRCALPHA)
        dim.fill((0, 0, 0, 140))
        s.blit(dim, (0, 0))
        dw, dh = 600, 330
        box = pygame.Rect((W - dw) // 2, (H - dh) // 2, dw, dh)
        chamfer(s, PANEL, box, border_radius=8)
        chamfer(s, CARD_EDGE, box, 1, border_radius=8)
        x, y, iw = box.x + 20, box.y + 16, dw - 40
        self.text("Calibrate " + self.describe(c["src"]), (x, y), self.big, max_w=iw)
        y += 34
        connected = v is not None
        if not connected:
            self.text("Device not connected.", (x, y), self.small, WARN)
            v = 0.0
        else:
            self.text("1. Move the axis all the way to both ends a few times.", (x, y), self.small, DIM)
            y += 20
            self.text("2. Let go of it (or put it in the middle), then click Set center."
                      if c["centered"] else "2. No center: the ends map straight to -1 and +1 (throttles, sliders).",
                      (x, y), self.small, DIM)
        y += 32

        # raw bar with the recorded ends (orange) and center (blue)
        scale = max(1.0, abs(c["min"]), abs(c["max"]), abs(v))
        self.text("Raw", (x, y + 2), self.small)
        bar = pygame.Rect(x + 70, y + 6, iw - 70, 14)
        draw_bar(s, bar, max(-1.0, min(1.0, v / scale)), ACCENT)

        def mark(val, color):
            px = bar.x + int((val / scale + 1) / 2 * bar.w)
            pygame.draw.line(s, color, (px, bar.y - 5), (px, bar.bottom + 4), 3)
        mark(c["min"], HOT)
        mark(c["max"], HOT)
        if c["centered"] and c["center"] is not None:
            mark(c["center"], GOOD)
        y += 28
        ctr = f"{c['center']:+.3f}" if c["centered"] and c["center"] is not None else "none"
        self.text(f"now {v:+.3f}    min {c['min']:+.3f}    center {ctr}    max {c['max']:+.3f}",
                  (x + 70, y), self.small, DIM)
        y += 34

        cal, why = self.calib_values()
        self.text("Result", (x, y + 2), self.small)
        bar2 = pygame.Rect(x + 70, y + 6, iw - 140, 14)
        res = apply_calibration(v, cal) if cal else 0.0
        draw_bar(s, bar2, res, GOOD if cal else BAR_GRAY)
        self.text(f"{res:+.2f}" if cal else "-", (bar2.right + 12, y + 2), self.small, DIM)
        y += 40

        bh = 30
        self.button(pygame.Rect(x, y, 120, bh), "Set center", self.calib_set_center, enabled=connected)
        self.button(pygame.Rect(x + 130, y, 170, bh), "Has a center: " + ("yes" if c["centered"] else "no"),
                    self.calib_toggle_center)
        self.button(pygame.Rect(x + 310, y, 100, bh), "Start over", self.calib_restart)
        y += bh + 14
        if c["msg"]:
            self.text(c["msg"], (x, y), self.small, WARN, max_w=iw)
        self.button(pygame.Rect(box.right - 240, box.bottom - 50, 100, bh), "Cancel", self.calib_cancel)
        self.button(pygame.Rect(box.right - 130, box.bottom - 50, 110, bh), "Apply", self.calib_apply,
                    color=BUTTON_ACTIVE if cal else None)

    def set_vid(self, vid, kind="vjoy"):
        self.kind = kind
        self.vid = vid
        self.scroll["r"] = 0
        if kind == "vjoy" and self.selected and self.selected["kind"] in ("button", "hatdir"):
            self.btn_target = self.next_free_button(vid)

    # ------------------------------------------------------------ main loop
    def draw_frame(self, now):
        self.hits = []
        self.rhits = []
        GLOWS.clear()
        self.screen.fill(BG)
        self.draw_inputs(now)
        self.draw_outputs(now)
        apply_glow(self.screen)
        self.draw_overlay()

    def run(self, max_frames=None):
        clock = pygame.time.Clock()
        frames = 0
        last_draw = 0.0
        clicks = []
        rclicks = []
        running = True
        while running:
            now = time.monotonic()
            for e in pygame.event.get():
                if e.type == pygame.QUIT:
                    if self.dirty and not self.confirm_quit:
                        self.confirm_quit = True
                        self.status = "Unsaved changes! Click Save, or close again to discard them."
                    else:
                        running = False
                elif self.inputs.handle_event(e):
                    pass
                elif e.type == pygame.MOUSEWHEEL:
                    side = "l" if pygame.mouse.get_pos()[0] < self.left_w() else "r"
                    self.scroll[side] = max(0, min(self.max_scroll[side], self.scroll[side] - e.y * 50))
                elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                    clicks.append(e.pos)
                elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 3:
                    rclicks.append(e.pos)
                elif e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE:
                    self.menu = None
                    self.calib = None
                elif e.type == pygame.WINDOWMINIMIZED:
                    self.minimized = True
                elif e.type in (pygame.WINDOWRESTORED, pygame.WINDOWMAXIMIZED, pygame.WINDOWSHOWN):
                    self.minimized = False

            self.inputs.poll()
            self.outputs = compute_outputs(self.cfg, self.inputs)
            self.out.write(self.outputs)
            self.xbox_outputs = compute_xbox(self.cfg, self.inputs)
            self.xout.write(self.xbox_outputs)
            if self.calib:
                self.update_calibration()  # catch the ends between frames too

            if not self.minimized and now - last_draw >= DRAW_INTERVAL:
                last_draw = now
                self.draw_frame(now)
                for pos in clicks:
                    for rect, fn in reversed(self.hits):
                        if rect.collidepoint(pos):
                            fn()
                            break
                for pos in rclicks:
                    if self.calib:
                        break
                    self.menu = None
                    for rect, fn in reversed(self.rhits):
                        if rect.collidepoint(pos):
                            fn(pos)
                            break
                clicks = []
                rclicks = []
                pygame.display.flip()
                frames += 1
                if max_frames is not None and frames >= max_frames:
                    break
            clock.tick(500)
        self.out.close()
        self.xout.close()
        pygame.quit()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Joystick Mapper editor")
    ap.add_argument("--import", dest="import_path", help="Joystick Gremlin profile (.xml) to import at start")
    args = ap.parse_args()
    try:
        App(args.import_path).run()
    except SystemExit:
        raise
    except BaseException as e:
        if isinstance(e, KeyboardInterrupt):
            raise
        fatal(f"Joystick Mapper stopped because of an error:\n\n{type(e).__name__}: {e}", traceback.format_exc())
