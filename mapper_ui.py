"""Joystick Mapper - map axes, buttons and hats from any number of devices (incl. the
SpaceNavigator) onto vJoy devices. Several inputs on one vJoy axis are added together.
While this window is open it also feeds vJoy (switch with the Output button).

    python mapper_ui.py                    # open the editor
    python mapper_ui.py --import file.xml  # start by importing a Joystick Gremlin profile
"""
import argparse
import copy
import json
import os
import sys
import time
import warnings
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
                             IN_RANGE_LABELS, OUT_HALF_LABELS, SPACENAV_ID, VJOY_AXES,
                             XBOX_AXES, XBOX_AXIS_LABELS, XBOX_BUTTONS, XBOX_TRIGGERS, Inputs, VJoyOutput,
                             XboxOutput, all_outputs, apply_calibration, compute_outputs, compute_xbox, curve_label, default_config,
                             apply_curve, apply_ranges, curve_points,
                             input_key, load_config, pov_key, save_config, vjoy_out, xbox_out, XBOX_DPAD)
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
BAR_IN = (176, 176, 181)        # input bars at rest
BAR_IN_HOT = (222, 222, 227)    # input bars while moving: softer than pure white
MAPPED_BG = (48, 48, 53)        # button cells that are mapped somewhere
BAR_GRAY = (96, 96, 101)        # output preview bars by default
CARD = (24, 24, 26)             # background of one output's group on the right
CARD_EDGE = (66, 66, 71)
CARD_LINE = (42, 42, 45)        # separators inside a card
BAR_BG = (8, 8, 9)
TICK = (78, 78, 83)
GOOD = (124, 204, 120)
BAR_GOOD = (128, 180, 126)      # output bars while sent: a calmer green than the status text
OUT_ON = (164, 228, 161)        # pressed output buttons / POV directions: the bars' green, brighter
OUT_ON_IDLE = (150, 150, 155)   # ... pressed, but that output isn't being sent (off, disabled, in use)
WARN = (236, 92, 80)
MIN_W, MIN_H = 1140, 640  # smallest window: below that the columns would not fit
COL_GAP = 48  # between the output overview and the details: the focus shape's joint runs here
FOCUS_BG = (29, 29, 33)    # the shape joining the clicked overview row and its details: dark, subtle
FOCUS_EDGE = (56, 56, 62)  # its outline
HOVER = (14, 14, 16)  # added to an element under the mouse
SELECT_EDGE = (58, 92, 140)  # subtle blue border around the selected input in the details
ADD_TINT = (40, 40, 44)         # rows the selected input can be added to
SELECT = (104, 156, 224)        # blue: the input you clicked, and everything on the right that belongs to it
SELECT_BG = (24, 44, 71)        # #182c47 - behind its mappings on the right
SELECT_BTN = (34, 62, 100)      # "+ Add" / "Map" buttons it can be added with (a step lighter than #182c47)
GLOW = 1.5
MOVE_THRESHOLD = 0.10
ROW_H = 28
SRC_GAP = 16  # space between the mapped inputs of one output in the details
FRAME_PAD = 7  # space between the selected input's blue border and its name / buttons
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


HINT = 0.09  # how strongly the empty part of a bar shows its active color


def _track(surf, rect, color):
    """Empty bar background with a faint, segmented tint of the color the bar has when active
    (white for inputs, green for outputs)."""
    hint = {BAR_IN: BAR_IN_HOT, BAR_GRAY: BAR_GOOD}.get(color, color)
    pygame.draw.rect(surf, blend(BAR_BG, hint, HINT), rect)
    _segments(surf, rect, rect)


def draw_bar(surf, rect, v, color):
    _track(surf, rect, color)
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


def draw_axis_bar(surf, rect, v, color, trigger=False, centered=True):
    """An output axis: triggers (0..1) and uncentered axes (-1..1 shown as empty..full) fill from the left."""
    if trigger:
        draw_bar01(surf, rect, v, color)
    elif centered:
        draw_bar(surf, rect, v, color)
    else:
        draw_bar01(surf, rect, (v + 1) / 2, color)


def draw_bar01(surf, rect, v, color):
    _track(surf, rect, color)
    fill = pygame.Rect(rect.x, rect.y, int(v * rect.w), rect.h)
    if fill.w > 0:
        pygame.draw.rect(surf, color, fill)
        _segments(surf, rect, fill)
        if color not in NO_GLOW:
            add_glow(surf, fill, color)
    _ticks(surf, rect)


# Arrow icons next to output axes: every picture in axis_icons/ (ours are drawn by make_axis_icons.py, users can
# add their own). The config stores the file name without its extension; axes have no icon until one is picked.
ICON_DIR = os.path.join(HERE, "axis_icons")
ICON_EXTS = (".png", ".svg", ".jpg", ".jpeg", ".bmp", ".gif", ".webp")
ICON_SIZE = (28, 20)
# our icons' names before they were files
OLD_ICON_NAMES = {"yaw": "Yaw", "pitch": "Pitch", "roll": "Roll", "lateral": "Strafe left-right",
                  "vertical": "Strafe up-down", "thrust": "Forward thrust", "forward": "Forward-back"}
_ICON_FILES = None  # {name: path}, read again by refresh_icons()
_ICON_CACHE = {}


def curve_glyph(surf, rect, src, color):
    """A tiny picture of an input's mapping (for its curve button): its curve, with In / Out applied."""
    curve = src.get("curve")
    pygame.draw.line(surf, TICK, rect.bottomleft, (rect.right, rect.bottom))
    pygame.draw.line(surf, TICK, rect.bottomleft, rect.topleft)
    pts = [((x + 1) / 2 * rect.w, rect.h - (apply_ranges(apply_curve(x, curve), src) + 1) / 2 * rect.h)
           for x in (-1 + i / 12 for i in range(25))]
    line, pad = aa_lines(rect.size, pts, color, 1.6)
    surf.blit(line, (rect.x - pad, rect.y - pad))


_AA_LINES = {}


_AA_DISCS = {}


def aa_disc(surf, pos, radius, color, edge=None, edge_w=0.0, k=6):
    """A smooth filled circle (with an optional ring around it) at a sub-pixel position: drawn k times larger,
    scaled down, cached by size, color and position within the pixel (in quarters)."""
    x, y = pos
    ix, iy = int(x // 1), int(y // 1)
    fx, fy = round((x - ix) * 4) / 4, round((y - iy) * 4) / 4
    key = (radius, color, edge, edge_w, fx, fy)
    spr = _AA_DISCS.get(key)
    if spr is None:
        if len(_AA_DISCS) > 256:
            _AA_DISCS.clear()
        n = int(radius + edge_w) * 2 + 4
        big = pygame.Surface((n * k, n * k), pygame.SRCALPHA)
        c = ((n // 2 + fx) * k, (n // 2 + fy) * k)
        if edge is not None:
            pygame.draw.circle(big, edge, c, (radius + edge_w) * k)
        pygame.draw.circle(big, color, c, radius * k)
        spr = _AA_DISCS[key] = pygame.transform.smoothscale(big, (n, n))
    surf.blit(spr, (ix - spr.get_width() // 2, iy - spr.get_height() // 2))


def aa_lines(size, pts, color, width=2.0, k=6):
    """A smooth (antialiased) line through pts, drawn k times larger and scaled down. Returns (surface, pad):
    blit it at (x - pad, y - pad), where (x, y) is what the points are relative to."""
    key = (size, tuple((round(x, 2), round(y, 2)) for x, y in pts), color, width)
    if key not in _AA_LINES:
        if len(_AA_LINES) > 64:
            _AA_LINES.clear()
        pad = int(width) + 2
        w, h = size[0] + 2 * pad, size[1] + 2 * pad
        big = pygame.Surface((w * k, h * k), pygame.SRCALPHA)
        sp = [((x + pad) * k, (y + pad) * k) for x, y in pts]
        r = width * k / 2
        pygame.draw.lines(big, color, False, sp, max(1, round(width * k)))
        for p in sp:  # round joints
            pygame.draw.circle(big, color, p, r)
        _AA_LINES[key] = (pygame.transform.smoothscale(big, (w, h)), pad)
    return _AA_LINES[key]


def refresh_icons():
    """Reads the icon folder again (new, changed or deleted pictures)."""
    global _ICON_FILES
    _ICON_FILES = None
    _ICON_CACHE.clear()


def icon_files():
    """{name: path} of the pictures in the icon folder, sorted by name."""
    global _ICON_FILES
    if _ICON_FILES is None:
        try:
            files = sorted(os.listdir(ICON_DIR), key=str.lower)
        except OSError:
            files = []
        _ICON_FILES = {}
        for f in files:
            stem, ext = os.path.splitext(f)
            if ext.lower() in ICON_EXTS and stem not in _ICON_FILES:
                _ICON_FILES[stem] = os.path.join(ICON_DIR, f)
    return _ICON_FILES


def axis_icon(name, size=ICON_SIZE):
    """The picture called name, fitted into size with its proportions kept; None if missing or unreadable."""
    key = (name, size)
    if key not in _ICON_CACHE:
        icon = None
        path = icon_files().get(name)
        if path:
            try:
                img = pygame.image.load(path)
                img = img.convert_alpha() if pygame.display.get_surface() else img.convert(32, pygame.SRCALPHA)
                f = min(size[0] / img.get_width(), size[1] / img.get_height())
                w, h = max(1, round(img.get_width() * f)), max(1, round(img.get_height() * f))
                icon = pygame.Surface(size, pygame.SRCALPHA)
                icon.blit(pygame.transform.smoothscale(img, (w, h)), ((size[0] - w) // 2, (size[1] - h) // 2))
            except (pygame.error, ValueError, OSError, ZeroDivisionError):
                icon = None
        _ICON_CACHE[key] = icon
    return _ICON_CACHE[key]


def blit_icon(surf, name, pos):
    icon = axis_icon(name)
    if icon:
        surf.blit(icon, pos)


APP_ID = "JoystickMapper.Editor"
ICON_SVG = os.path.join(HERE, "Icon.svg")
LOGO_LINE = (22, 22, 25)  # barely lighter than BG
_LOGO = {}


def svg_outlines(path):
    """The shapes of a simple SVG (paths of straight lines and curves, rectangles) as closed polygons in
    viewBox units, plus the viewBox size. Curves are flattened into short lines."""
    import re
    import xml.etree.ElementTree as ET
    root = ET.parse(path).getroot()
    vb = [float(v) for v in root.get("viewBox", "0 0 100 100").replace(",", " ").split()]
    shapes = []
    for el in root.iter():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag == "rect":
            x, y = float(el.get("x", 0)), float(el.get("y", 0))
            w, h = float(el.get("width", 0)), float(el.get("height", 0))
            shapes.append([(x, y), (x + w, y), (x + w, y + h), (x, y + h)])
        elif tag == "path" and el.get("d"):
            tokens = re.findall(r"[MmLlHhVvCcZz]|-?(?:\d+\.?\d*|\.\d+)(?:e-?\d+)?", el.get("d"))
            pts, cur, start, cmd, k = [], (0.0, 0.0), (0.0, 0.0), "M", 0

            def num():
                nonlocal k
                k += 1
                return float(tokens[k - 1])
            while k < len(tokens):
                if tokens[k].isalpha():
                    cmd = tokens[k]
                    k += 1
                    if cmd in "Zz":
                        if len(pts) > 2:
                            shapes.append(pts)
                        pts, cur = [], start
                        continue
                rel = cmd.islower()
                ox, oy = cur if rel else (0.0, 0.0)
                c = cmd.upper()
                if c in "ML":
                    cur = (ox + num(), oy + num())
                    if c == "M":
                        if len(pts) > 2:
                            shapes.append(pts)
                        pts, start = [cur], cur
                        cmd = "l" if rel else "L"  # more pairs after a move are lines
                    else:
                        pts.append(cur)
                elif c == "H":
                    cur = ((cur[0] if rel else 0.0) + num(), cur[1])
                    pts.append(cur)
                elif c == "V":
                    cur = (cur[0], (cur[1] if rel else 0.0) + num())
                    pts.append(cur)
                elif c == "C":
                    p1 = (ox + num(), oy + num())
                    p2 = (ox + num(), oy + num())
                    p3 = (ox + num(), oy + num())
                    p0 = cur
                    for n in range(1, 17):
                        t = n / 16
                        a, b, c_, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t ** 3
                        pts.append((a * p0[0] + b * p1[0] + c_ * p2[0] + d * p3[0],
                                    a * p0[1] + b * p1[1] + c_ * p2[1] + d * p3[1]))
                    cur = p3
                else:
                    k += 1  # unknown: skip
            if len(pts) > 2:
                shapes.append(pts)
    return shapes, (vb[2], vb[3])


def logo_outline(size, color=LOGO_LINE):
    """The logo's shapes as thin, smooth outlines (a faint watermark); None if Icon.svg can't be read."""
    if size not in _LOGO:
        out = None
        try:
            shapes, (vw, vh) = svg_outlines(ICON_SVG)
            k = 4  # drawn 4x larger, then scaled down smoothly: no pixel steps
            f = size * k / max(vw, vh)
            big = pygame.Surface((size * k, size * k), pygame.SRCALPHA)
            for pts in shapes:
                pygame.draw.lines(big, color, True, [(x * f, y * f) for x, y in pts], 6)
                for x, y in pts:  # round the corners of the thick lines
                    pygame.draw.circle(big, color, (x * f, y * f), 3)
            out = pygame.transform.smoothscale(big, (size, size))
        except (OSError, ValueError, IndexError, SyntaxError, pygame.error):
            out = None
        _LOGO[size] = out
    return _LOGO[size]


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


def color_title_bar():
    """Gives the window's title bar the app's background color (Windows 11). Windows 10 gets a dark
    title bar instead; anything older keeps the default."""
    try:
        import ctypes
        hwnd = pygame.display.get_wm_info().get("window")
        if not hwnd:
            return
        dwm = ctypes.windll.dwmapi

        def put(attr, value):
            v = ctypes.c_int(value)
            return dwm.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), attr, ctypes.byref(v), ctypes.sizeof(v))

        def colorref(rgb):
            return rgb[0] | rgb[1] << 8 | rgb[2] << 16

        put(20, 1)  # DWMWA_USE_IMMERSIVE_DARK_MODE: dark buttons and text, also on Windows 10
        put(35, colorref(BG))    # DWMWA_CAPTION_COLOR (Windows 11)
        put(34, colorref(BG))    # DWMWA_BORDER_COLOR
        put(36, colorref(DIM))   # DWMWA_TEXT_COLOR
    except Exception:
        pass  # not Windows, or too old: keep the default title bar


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
        # the three columns need about 1140 px; never start bigger than the screen, never get narrower than that
        try:
            dw, dh = pygame.display.get_desktop_sizes()[0]
        except (pygame.error, IndexError):
            dw, dh = 1920, 1080
        self.screen = pygame.display.set_mode((min(1480, dw - 40), min(900, dh - 80)), pygame.RESIZABLE)
        self.min_size = (min(MIN_W, dw), min(MIN_H, dh - 80))
        try:
            with warnings.catch_warnings():  # from_display_module is deprecated in pygame-ce 2.5, still works
                warnings.simplefilter("ignore", DeprecationWarning)
                pygame.Window.from_display_module().minimum_size = self.min_size
        except (AttributeError, pygame.error):
            pass  # not available: the VIDEORESIZE handler below puts the size back instead
        pygame.display.set_caption("Joystick Mapper")
        color_title_bar()
        # Segoe UI (Windows' own UI font) for readability, Semibold for headings
        self.font = load_font(("segoeui.ttf",), 16)
        self.small = load_font(("segoeui.ttf",), 14)
        self.big = load_font(("seguisb.ttf", "segoeui.ttf"), 19)
        self.bold = load_font(("seguisb.ttf", "segoeui.ttf"), 16)
        self._text_cache = {}
        self._fit_cache = {}
        self.dirty = False
        self.quit_dialog = False  # "unsaved changes" dialog when closing
        self.quit_now = False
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
        self.scroll = {"l": 0, "m": 0, "r": 0}      # inputs, output overview, output details
        self.max_scroll = {"l": 0, "m": 0, "r": 0}
        self.focus = None  # output shown in the details column: (section, key), e.g. ("axes", "x")
        # Click targets, rebuilt on every draw: (rect, fn). The last one added is on top and wins.
        self.hits = []       # left click: fn()
        self.rhits = []      # right click (tabs, device names, axis icons, curve points, ...): fn(pos)
        # open context menu: {"pos": (x, y), "items": [(label, fn, enabled[, icon]), ...],
        #                     optional "title": shown on top, "current": label of the item to highlight}
        self.menu = None
        self.calib = None    # open calibration dialog state, see open_calibration()
        self.curve_open = None  # the mapped axis input whose curve editor is open in the details
        self.drag = None     # while the left mouse button is held: called with the mouse position each frame
        self.outputs = {}
        self.minimized = False
        if import_path:
            self.do_import(import_path, ask=False)  # asked for on the command line: no question

    # ------------------------------------------------------------ helpers
    def size(self):
        return self.screen.get_size()

    def left_w(self):
        return max(420, int(self.size()[0] * 0.31))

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
        self.status = msg + "  (not saved yet)"

    def touch(self, key, active, now):
        """Track activity for glow + 'last used'. active: float for axes, bool for buttons.
        Returns the time this input last moved / was pressed (-1e9 = never), for fading the glow."""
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
    def toggle_focus(self, key):
        """Click on an output: focus it, or unfocus it when it already is."""
        self.set_focus(None if self.focus == key else key)

    def set_focus(self, key):
        self.focus = key
        self.scroll["r"] = 0
        self.curve_open = None
        if key and key[0] == "buttons" and self.kind == "vjoy":
            self.btn_target = int(key[1])

    def first_output_with(self, src):
        """The first output on the current tab that the input is mapped to, as a focus key (or None)."""
        if str(self.vid) not in self.cfg.get(self.kind, {}):
            return None
        out = self.target_out()
        order = VJOY_AXES if self.kind == "vjoy" else XBOX_AXES
        for a in order:
            if any(input_key(x) == input_key(src) for x in out["axes"].get(a, [])):
                return ("axes", a)
        for section in ("povs", "buttons"):
            for k, srcs in out[section].items():
                if any(input_key(x) == input_key(src) for x in srcs):
                    return (section, k)
        return None

    def toggle_select(self, src):
        """Click on an input: selects it; a second click on the selected one unselects it."""
        if self.selected is not None and input_key(self.selected) == input_key(src):
            self.selected = None
        else:
            self.select(src)

    def select(self, src):
        self.selected = src
        found = self.first_output_with(src)
        if found:
            self.focus = found
            self.scroll["r"] = 0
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
        self.focus = ("axes", axis)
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
        self.focus = ("buttons", name)
        self.changed(f"{self.describe(src)} -> {self.target_name()} {name}")

    def set_out_half(self, src, half):
        if half is None:
            src.pop("out_half", None)
        else:
            src["out_half"] = half
        self.changed(OUT_HALF_LABELS[half])

    def set_range(self, src, rng):
        if rng == "full":
            src.pop("range", None)
        else:
            src["range"] = rng
        self.changed(IN_RANGE_LABELS[rng])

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
        self.focus = ("buttons", str(self.btn_target))
        self.changed(f"{self.describe(src)} -> vJoy {self.vid} button {self.btn_target}")
        self.btn_target = self.next_free_button(self.vid, self.btn_target)

    def add_pov_dir(self, key):
        """Maps the selected button or hat direction to one direction of a vJoy POV hat ("1-up")."""
        s = self.selected
        src = {"dev": s["dev"], "kind": s["kind"], "index": s["index"]}
        if s["kind"] == "hatdir":
            src["dir"] = s["dir"]
        srcs = vjoy_out(self.cfg, self.vid)["povs"].setdefault(key, [])
        if any(input_key(x) == input_key(src) for x in srcs):
            self.status = "Already mapped there"
            return
        srcs.append(src)
        self.focus = ("povs", key)
        self.changed(f"{self.describe(src)} -> vJoy {self.vid} {self.pov_label(key)}")

    @staticmethod
    def pov_label(key):
        n, _, d = key.partition("-")
        return f"POV {n} {HAT_ARROWS.get(d, '')}".strip()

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
        povs_used = {int(k.partition("-")[0]) for k, v in out["povs"].items() if v}
        mapped = {input_key(s) for srcs in out["povs"].values() for s in srcs}
        p = 1
        for h in range(dev.num_hats):
            dirs = [{"dev": dev.id, "kind": "hatdir", "index": h, "dir": d} for d in HAT_DIRS]
            if any(input_key(src) in mapped for src in dirs):
                continue
            while p in povs_used:
                p += 1
            if info and p > info["povs"]:
                break
            for src in dirs:
                out["povs"][pov_key(p, src["dir"])] = [src]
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
        if dev.num_hats and not any(out["buttons"].get(b) for b in XBOX_DPAD.values()):
            for d, b in XBOX_DPAD.items():  # the first hat becomes the D-pad
                out["buttons"][b] = [{"dev": dev.id, "kind": "hatdir", "index": 0, "dir": d}]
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

    # ------------------------------------------------------------ curve editor
    def toggle_curve_editor(self, src):
        self.curve_open = None if self.curve_open is src else src

    def set_curve_preset(self, src, name):
        if name == "Linear":
            src.pop("curve", None)
        else:
            src["curve"] = {"preset": name}
        self.changed(f"Curve: {name}")

    @staticmethod
    def custom_curve(src):
        """The input's curve as editable points: converts a preset (or an imported smooth curve) first."""
        c = src.get("curve")
        if c and "preset" not in c and c.get("type") != "bezier" and len(c.get("points") or []) >= 2:
            return c
        pts = curve_points(c)
        odd = all(abs(a[0] + b[0]) < 0.01 and abs(a[1] + b[1]) < 0.01 for a, b in zip(pts, reversed(pts)))
        src["curve"] = c = {"type": "linear", "points": pts, "mirror": odd}  # presets are the same both ways
        return c

    def make_curve_custom(self, src):
        self.custom_curve(src)
        self.changed("Curve: Custom")

    def toggle_curve_mirror(self, src):
        c = self.custom_curve(src)
        c["mirror"] = not c.get("mirror")
        if c["mirror"]:  # the right half decides, the left half follows it
            right = [p for p in c["points"] if p[0] > 0.02] or [[1.0, 1.0]]
            c["points"] = [[-x, -y] for x, y in reversed(right)] + [[0.0, 0.0]] + right
        self.changed("Curve mirror " + ("on" if c["mirror"] else "off"))

    def curve_to_graph(self, g, x, y):
        return g.x + (x + 1) / 2 * (g.w - 1), g.y + (1 - y) / 2 * (g.h - 1)

    def graph_to_curve(self, g, pos):
        x = (pos[0] - g.x) / (g.w - 1) * 2 - 1
        y = 1 - (pos[1] - g.y) / (g.h - 1) * 2
        return max(-1.0, min(1.0, x)), max(-1.0, min(1.0, y))

    def curve_point_at(self, curve, g, pos, reach=9):
        """Index of the point of a custom curve under the mouse, or None."""
        best, best_d = None, reach * reach
        for i, (x, y) in enumerate((curve or {}).get("points") or []):
            px, py = self.curve_to_graph(g, x, y)
            d = (px - pos[0]) ** 2 + (py - pos[1]) ** 2
            if d <= best_d:
                best, best_d = i, d
        return best

    def curve_press(self, src):
        """Left click on the graph: grab the point under the mouse, or add one there, then drag it."""
        g = self._curve_graph
        pos = self.mouse_pos()
        c = self.custom_curve(src)
        pts = c["points"]
        i = self.curve_point_at(c, g, pos)
        if i is None:
            x, y = self.graph_to_curve(g, pos)
            if any(abs(px - x) < 0.04 for px, _ in pts) or (c.get("mirror") and abs(x) < 0.04):
                return
            pts.append([round(x, 3), round(y, 3)])
            if c.get("mirror"):
                pts.append([round(-x, 3), round(-y, 3)])
            pts.sort()
            i = next(n for n, p in enumerate(pts) if p[0] == round(x, 3))
        self.changed("Curve: Custom")
        self.drag = lambda p, s_=src, i_=i: self.curve_drag(s_, i_, p)

    def curve_drag(self, src, i, pos):
        c = src.get("curve") or {}
        pts = c.get("points") or []
        g = getattr(self, "_curve_graph", None)
        if g is None or self.curve_open is not src or i >= len(pts):
            self.drag = None
            return
        n = len(pts)
        x, y = self.graph_to_curve(g, pos)
        mirror = c.get("mirror")
        # a mirrored curve's points are symmetric around the middle: point i's partner is n - 1 - i
        if mirror and i == n - 1 - i:
            return  # the middle of a mirrored curve stays at 0
        if i == 0 or i == n - 1:
            x = pts[i][0]  # the ends stay at -1 / +1
        else:
            lo, hi = pts[i - 1][0] + 0.02, pts[i + 1][0] - 0.02
            if mirror:
                lo, hi = (max(lo, 0.02), hi) if i > (n - 1) / 2 else (lo, min(hi, -0.02))
            x = max(lo, min(hi, x))
        pts[i] = [round(x, 3), round(y, 3)]
        if mirror:
            pts[n - 1 - i] = [round(-x, 3), round(-y, 3)]
        self.dirty = True

    def curve_remove(self, src, pos):
        """Right click on a point of a custom curve: remove it (not the ends)."""
        c = src.get("curve") or {}
        pts = c.get("points") or []
        i = self.curve_point_at(c, self._curve_graph, pos)
        if i is None or i == 0 or i == len(pts) - 1 or (c.get("mirror") and i == len(pts) - 1 - i):
            return
        drop = {i, len(pts) - 1 - i} if c.get("mirror") else {i}
        c["points"] = [p for n, p in enumerate(pts) if n not in drop]
        self.changed("Curve point removed")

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

    def confirm(self, pos, question, fn, ok="Delete"):
        self.menu = {"pos": pos, "title": question, "items": [(ok, fn, True), ("Cancel", lambda: None, True)]}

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

    def file_dialog(self, save=False, **kw):
        """Windows file dialog (tkinter). Returns the chosen path or None."""
        try:
            import tkinter as tk
            from tkinter import filedialog
            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            path = (filedialog.asksaveasfilename if save else filedialog.askopenfilename)(parent=root, **kw)
            root.destroy()
            return path or None
        except Exception as e:
            self.status = f"No file dialog ({e}). Use: python mapper_ui.py --import file.xml"
            return None

    def pick_file(self):
        return self.file_dialog(title="Import a configuration or a Joystick Gremlin profile",
                                filetypes=[("Joystick Mapper configuration or Gremlin profile", "*.json *.xml"),
                                           ("Joystick Mapper configuration", "*.json"),
                                           ("Joystick Gremlin profile", "*.xml"), ("All files", "*.*")])

    def do_import(self, path=None, ask=True):
        """Import replaces the current configuration, after asking: a Joystick Mapper configuration
        (.json) as it is, a Joystick Gremlin profile (.xml) as its mappings (calibration and SpaceNavigator
        settings are kept, Gremlin has none). Nothing is written until Save."""
        path = path or self.pick_file()
        if not path:
            return
        name = os.path.basename(path)
        try:
            if path.lower().endswith(".json"):
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                if not isinstance(data, dict) or not isinstance(data.get("vjoy", {}), dict) or                         not isinstance(data.get("xbox", {}), dict) or not ("vjoy" in data or "xbox" in data):
                    raise ValueError("not a Joystick Mapper configuration")
                new, skipped = load_config(path), []
            else:
                new = default_config()
                new["calibration"] = copy.deepcopy(self.cfg.get("calibration", {}))
                new["spacenav"] = copy.deepcopy(self.cfg.get("spacenav", new["spacenav"]))
                new["icons"] = copy.deepcopy(self.cfg.get("icons", {}))
                new["uncentered"] = copy.deepcopy(self.cfg.get("uncentered", {}))
                _, skipped = import_profile(path, new)
        except Exception as e:  # unreadable file, bad JSON (a ValueError) or XML
            self.status = f"Import failed: {e}"
            return
        for s in skipped:
            print("Import skipped:", s)
        n = sum(len(srcs) for _, _, out in all_outputs(new) for sec in ("axes", "buttons", "povs")
                for srcs in out.get(sec, {}).values())

        def apply():
            self.cfg = new
            self.inputs.set_config(self.cfg)
            self.focus = None
            if self.selected:
                self.focus = self.first_output_with(self.selected)
            msg = f"Imported {name}: {n} mappings"
            if skipped:
                msg += f" ({len(skipped)} things skipped - see console)"
            self.changed(msg)

        if ask:
            self.confirm(pygame.mouse.get_pos(),
                         f"Replace the current configuration with {name} ({n} mappings)?", apply, ok="Replace")
        else:
            apply()

    def do_export(self):
        """Export: writes what the editor shows now (also unsaved changes) to a file of your choice."""
        path = self.file_dialog(save=True, title="Export the configuration", defaultextension=".json",
                                initialfile="joystick-mapper-config.json",
                                filetypes=[("Joystick Mapper configuration", "*.json")])
        if not path:
            return
        try:
            save_config(self.cfg, path)
            self.status = f"Exported to {path}"
        except OSError as e:
            self.status = f"Export failed: {e}"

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
        """Name of one mapped input on the right; blue if it is the selected input."""
        color = SELECT if self.is_selected(src) else TEXT
        self.text(prefix + self.describe(src), (tx, rect.y + dy), self.small, color, max_w=max_w)

    def input_bar(self, src, rect):
        """The raw (calibrated) value of a mapped axis input, as on the left: white while it moves."""
        dev = self.inputs.devices.get(src["dev"])
        if dev is None or not dev.connected:
            self.text("not connected", (rect.x, rect.y - 4), self.small, WARN)
            return
        v = self.inputs.axis(dev, src["index"])
        t = self.track.get(input_key({"dev": src["dev"], "kind": "axis", "index": src["index"]}))
        moving = t is not None and time.monotonic() - t[1] < GLOW
        draw_bar(self.screen, rect, v, BAR_IN_HOT if moving else BAR_IN)

    def select_frame(self, src, rect):
        """Subtle blue border around one mapped input if it is the selected input. rect: what it holds (its name
        and its buttons); the border keeps FRAME_PAD away from that."""
        rect = rect.inflate(2 * FRAME_PAD, 2 * FRAME_PAD)
        if self.is_selected(src):  # drawn first: the glow sits behind the input's name and buttons
            c = tuple(int(ch * 0.1) for ch in SELECT)
            self.screen.blit(_glow_sprite(rect.w, rect.h, c), (rect.x - GLOW_MARGIN, rect.y - GLOW_MARGIN),
                             special_flags=pygame.BLEND_RGB_ADD)
            chamfer(self.screen, SELECT_EDGE, rect, 1, border_radius=4)

    def section(self, title, x0, w, y):
        """Section heading in caps."""
        self.text(title.upper(), (x0, y), self.big, ACCENT)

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
                self.hover(rect, r)
                self.hits.append((r, on_click))

    def click_area(self, rect, fn, clip):
        r = rect.clip(clip)
        if r.w > 0 and r.h > 0:
            self.hover(rect, r)
            self.hits.append((r, fn))

    def mouse_pos(self):
        if getattr(self, "mouse_override", None):
            return self.mouse_override
        return pygame.mouse.get_pos() if pygame.mouse.get_focused() else (-1, -1)  # mouse outside the window

    def hover(self, rect, visible):
        """Subtle hover: lightens a clickable element under the mouse (not while a menu / dialog is open)."""
        if ((self.menu or self.calib or self.quit_dialog) and not self._in_overlay) or not visible.collidepoint(self.mouse_pos()):
            return
        self._hovering = True
        light = pygame.Surface(rect.size)
        light.fill((0, 0, 0))
        chamfer(light, HOVER, pygame.Rect(0, 0, rect.w, rect.h), border_radius=3)
        clip = self.screen.get_clip()
        self.screen.set_clip(visible)
        self.screen.blit(light, rect.topleft, special_flags=pygame.BLEND_RGB_ADD)
        self.screen.set_clip(clip)

    # ------------------------------------------------------------ left: inputs
    def draw_inputs(self, now):
        s = self.screen
        lw, H = self.left_w(), self.size()[1]
        pygame.draw.rect(s, PANEL, (0, 0, lw, H))
        top = 6
        area = pygame.Rect(0, top, lw, H - top)
        s.set_clip(area)
        y = top + 4 - self.scroll["l"]
        here = {}  # input key -> how many outputs of the current tab it feeds
        cur = self.cfg.get(self.kind, {}).get(str(self.vid), {})
        for sec in ("axes", "buttons", "povs"):
            for srcs in cur.get(sec, {}).values():
                for x in srcs:
                    here[input_key(x)] = here.get(input_key(x), 0) + 1
        sel = input_key(self.selected) if self.selected else None

        for dev in self.inputs.ordered():
            title = dev.id if dev.connected else f"{dev.id}  ({dev.error})"
            # A device that simply isn't plugged in (e.g. no SpaceNavigator) is no error: gray, not red.
            color = ACCENT if dev.connected else (DIM if dev.error == "not found" else WARN)
            self.text(title, (16, y + 3), self.bold, color, max_w=lw - 260)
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
                is_sel = key == sel  # the selected input stays blue, also while it moves
                if is_sel:  # blue fill, outline and stripe: clearly the one being mapped
                    chamfer(s, SELECT_BG, row, border_radius=3)
                    chamfer(s, SELECT, row, 1, border_radius=3)
                    pygame.draw.rect(s, SELECT, pygame.Rect(row.x + 1, row.y + 4, 4, row.h - 8))
                    add_glow(s, row, SELECT, 0.35)
                else:
                    chamfer(s, ROW, row, border_radius=3)  # no flash when it moves, only the bar shows it
                self.text(dev.axis_label(i), (row.x + 10, row.y + 4), self.small, HOT if is_sel else TEXT, max_w=56)
                if self.inputs.calibration(dev.id, i):
                    self.text("cal", (row.x + 66, row.y + 4), self.small, ACCENT)
                bar = pygame.Rect(row.x + 96, row.y + 8, row.w - 96 - 100, row.h - 16)
                draw_bar(s, bar, v, BAR_IN_HOT if glow > 0 else BAR_IN)  # input bars stay white, also when selected
                self.text(f"{v:+.2f}", (bar.right + 10, row.y + 4), self.small, DIM)
                if key in here:  # number of outputs it feeds on this tab, like the overview's input count
                    self.text(f"×{here[key]}", (bar.right + 62, row.y + 4), self.small, DIM)
                self.click_area(row, lambda s_=src: self.toggle_select(s_), area)
                r = row.clip(area)
                if r.w > 0 and r.h > 0:
                    self.rhits.append((r, lambda pos, s_=src: self.open_axis_menu(s_, pos)))
                y += ROW_H

            cells = [({"dev": dev.id, "kind": "button", "index": i}, str(i + 1), 36) for i in range(dev.num_buttons)]
            for h in range(dev.num_hats):
                for d in HAT_DIRS:
                    cells.append(({"dev": dev.id, "kind": "hatdir", "index": h, "dir": d},
                                  f"{h + 1}{HAT_ARROWS[d]}", 36))
            x = 10
            if cells:
                y += 2
            for src, label, w in cells:
                if x + w > lw - 10:
                    x = 10
                    y += 30
                key = input_key(src)
                active = bool(self.inputs.read(src))
                self.touch(key, active, now)
                rect = pygame.Rect(x, y, w, 26)
                is_sel = key == sel  # the selected input stays blue, also while pressed
                hot = SELECT if is_sel else HOT
                if active:
                    bg = hot
                elif is_sel:
                    bg = SELECT_BTN
                elif key in here:  # mapped on the current tab
                    bg = MAPPED_BG
                else:
                    bg = ROW
                chamfer(s, bg, rect, border_radius=3)
                if active:
                    add_glow(s, rect, hot, 0.45)
                if is_sel:
                    chamfer(s, SELECT, rect, 1, border_radius=3)
                    add_glow(s, rect, SELECT, 0.4)
                surf = self.rendered(self.small, label, BG if active else (HOT if is_sel else TEXT))
                s.blit(surf, surf.get_rect(center=rect.center))
                self.click_area(rect, lambda s_=src: self.toggle_select(s_), area)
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

    # ------------------------------------------------------------ right: vJoy
    # ------------------------------------------------------------ right side: overview + details columns
    def columns(self):
        """(mid_x, mid_w, right_x, right_w): the output overview and the details of the focused output."""
        W = self.size()[0]
        lw = self.left_w()
        mid_x = lw + 14
        mid_w = max(300, int(W * 0.27))
        right_x = mid_x + mid_w + COL_GAP
        return mid_x, mid_w, right_x, max(320, W - right_x - 14)

    def draw_outputs(self, now):
        s = self.screen
        W, H = self.size()
        mid_x, mid_w, right_x, right_w = self.columns()
        x0, w = mid_x, right_x + right_w - mid_x  # the whole right side
        y = 10

        # tabs: vJoy devices, then virtual Xbox pads
        ids = self.out.available_ids()
        vjoy_ids = sorted(set(ids) | {int(v) for v in self.cfg["vjoy"]} | ({self.vid} if self.kind == "vjoy" else set()))
        # Xbox 1, every pad with mappings, and the one being edited; "+" adds a pad once all of those are in use
        xbox_ids = sorted({1} | {p for p in range(1, MAX_XBOX + 1) if self.xbox_configured(p)} |
                          ({self.vid} if self.kind == "xbox" else set()))
        tabs =[("vjoy", v, f"vJoy {v}", self.out.status(v)[0]) for v in vjoy_ids] + \
               [("xbox", p, f"Xbox {p}", self.xout.status(p)[0]) for p in xbox_ids]
        if len(xbox_ids) < MAX_XBOX and all(self.xbox_configured(p) for p in xbox_ids):
            new = min(p for p in range(1, MAX_XBOX + 1) if p not in xbox_ids)
            tabs.append(("new", new, "+", None))
        tx = x0
        for kind, tid, label, state in tabs:
            r = pygame.Rect(tx, y, 40 if kind == "new" else 80, 30)
            if r.right > x0 + w - 140:
                break
            if kind == "new":  # opens the next free Xbox pad
                self.button(r, "+", lambda t=tid: self.set_vid(t, "xbox"))
                tx += 46
                continue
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
        self.button(pygame.Rect(x0 + w - 170, y - 3, 170, 30),
                    f"{self.target_name()}: " + ("disabled" if off else "enabled"), self.toggle_target_enabled,
                    color=(92, 42, 38) if off else None)
        if self.kind == "xbox":
            state, msg = self.xout.status(self.vid)
            desc = "2 sticks, 2 triggers, 10 buttons, D-pad"
            label = f"Xbox {self.vid} (XInput)"
        else:
            info = self.vinfo()
            state, msg = self.out.status(self.vid)
            desc = f"{len(info['axes'])} axes, {info['buttons']} buttons, {info['povs']} POV hats" if info \
                else "not enabled in Configure vJoy"
            label = f"vJoy {self.vid}"
        self.text(f"{label}: {msg}   |   {desc}", (x0, y), self.small, {"ok": GOOD, "error": WARN}.get(state, DIM),
                  max_w=w - 180)
        y += 34

        if getattr(self, "_link_poly", None):
            pygame.draw.polygon(s, FOCUS_BG, self._link_poly)
        self._focus_rect = self._details_box = None
        if self.kind == "xbox":
            self.draw_xbox_overview(mid_x, mid_w, y)
        else:
            self.draw_vjoy_overview(mid_x, mid_w, y)
        self.draw_details(right_x, right_w, y)
        self.draw_focus_link(mid_x + mid_w)
        self.draw_bottom(x0, w)

    def draw_focus_link(self, mid_r):
        """One background around the output clicked in the overview and everything the details column shows
        for it, joined in the gap between the columns - shows that the right column belongs to that row."""
        r, box, area = self._focus_rect, self._details_box, getattr(self, "_overview_area", None)
        if r is None or box is None or area is None:
            self._link_changed = getattr(self, "_link_poly", None) is not None
            self._link_poly = None
            return
        s = self.screen
        r = r.clamp(area.inflate(0, -2))  # row scrolled away: the shape sticks to the edge of the column
        bt, bb, right = box
        x0, y0, y1 = r.x, r.top, r.bottom
        L, N = mid_r + 14, mid_r + COL_GAP - 12  # the joint: left edge of the details part, right edge of the neck
        if y0 < bt:  # row above the details: a neck in the gap joins them
            pts = [(x0, y0), (N, y0), (N, bt), (right, bt)]
        else:
            pts = [(x0, y0), (L, y0), (L, bt), (right, bt)]
        if y1 > bb:  # row below the details
            pts += [(right, bb), (N, bb), (N, y1), (x0, y1)]
        else:
            pts += [(right, bb), (L, bb), (L, y1), (x0, y1)]
        # the left end follows the element's own shape: top-left cut like its chamfer, bottom-left square
        cut = getattr(self, "_focus_cut", 6)
        clean = self.bevel(pts, corners={(x0, y0): cut, (x0, y1): 0})
        # the background is drawn before the columns, from this: a change needs one more frame
        self._link_changed = clean != getattr(self, "_link_poly", None)
        self._link_poly = clean
        pygame.draw.lines(s, FOCUS_EDGE, True, clean, 1)

    @staticmethod
    def bevel(pts, outer=6, inner=14, corners=None):
        """Cuts the corners of a right-angled polygon: outer corners a little (like the rest of the UI),
        inner corners more, so the joints flare out smoothly."""
        pts = [p for i, p in enumerate(pts) if p != pts[i - 1]]
        n = len(pts)
        # drop points in the middle of a straight edge
        pts = [p for i, p in enumerate(pts)
               if not ((pts[i - 1][0] == p[0] == pts[(i + 1) % n][0]) or (pts[i - 1][1] == p[1] == pts[(i + 1) % n][1]))]
        n = len(pts)
        area = sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))
        out = []
        for i, (x, y) in enumerate(pts):
            (px, py), (nx, ny) = pts[i - 1], pts[(i + 1) % n]
            cross = (x - px) * (ny - y) - (y - py) * (nx - x)
            want = outer if (cross > 0) == (area > 0) else inner
            want = (corners or {}).get((x, y), want)  # a corner with its own cut (0 = square)
            for qx, qy in ((px, py), (nx, ny)):
                d = max(abs(qx - x), abs(qy - y)) or 1
                c = min(want, d // 2)
                out.append((x + (qx - x) * c // d, y + (qy - y) * c // d))
        return [p for i, p in enumerate(out) if p != out[i - 1]]

    # ---- middle column: every output of the current tab, one compact row each
    def overview_area(self, x0, w, y):
        H = self.size()[1]
        self._overview_area = pygame.Rect(x0 - 6, y, w + 12, H - 64 - y - 6)
        return self._overview_area

    def overview_row(self, label, v, srcs, accepts, add_fn, focus_key, x0, w, yy, area, trigger=False,
                     missing=False):
        s = self.screen
        sel = self.selected
        ok = sel is not None and sel["kind"] in accepts and not missing
        has_sel = sel is not None and any(input_key(x) == input_key(sel) for x in srcs)
        focused = self.focus == focus_key
        row = pygame.Rect(x0, yy, w, 26)
        if not focused:  # the focused row sits on the focus shape
            chamfer(s, ROW if srcs else CARD, row, border_radius=3)
        if has_sel:
            pygame.draw.rect(s, SELECT, pygame.Rect(row.x, row.y + 4, 3, row.h - 8))
            add_glow(s, pygame.Rect(row.x, row.y, 3, row.h), SELECT, 0.5)
        if focused:
            self._focus_rect = row.inflate(8, 4)
            self._focus_cut = 7  # the row's chamfer (6) seen from 2-4 px outside
        self.click_area(row, lambda k=focus_key: self.toggle_focus(k), area)
        if focus_key[0] == "axes":  # right-click on the icon (or its empty spot): choose the icon
            vis = pygame.Rect(x0 + 43, yy + 1, 32, 24).clip(area)
            if vis.w > 0 and vis.h > 0:
                self.rhits.append((vis, lambda pos, k=focus_key[1]: self.open_icon_menu(k, pos)))
        self.text(label, (x0 + 10, yy + 3), self.small, WARN if missing else (TEXT if srcs else DIM), max_w=30)
        motion = self.axis_motion(focus_key)
        if motion:  # the motion this axis controls, as the user picked it
            blit_icon(s, motion, (x0 + 45, yy + 3))
        # columns: label at +10 | icon at +43 (32 wide) | bar from +77 | value (50) | count (36) | + Add (add_w)
        add_w = 58
        bar = pygame.Rect(x0 + 77, yy + 8, w - 77 - add_w - 36 - 50, 10)
        sending = (self.out if self.kind == "vjoy" else self.xout).status(self.vid)[0] == "ok"
        color = BAR_GOOD if (sending and srcs and not missing) else BAR_GRAY
        draw_axis_bar(s, bar, v, color, trigger, self.centered(focus_key[1]) if focus_key[0] == "axes" else True)
        self.text(f"{v:.2f}" if trigger else f"{v:+.2f}", (bar.right + 8, yy + 4), self.small, DIM)
        bar = bar.move(50, 0)  # the input count goes after the value
        if srcs:
            self.text(f"\u00d7{len(srcs)}", (bar.right + 8, yy + 4), self.small, DIM)  # number of inputs
        if ok and not has_sel:
            self.button(pygame.Rect(row.right - add_w - 2, yy + 2, add_w, 22), "+ Add",
                        lambda f=add_fn, k=focus_key: (f(), self.set_focus(k)), clip=area, color=SELECT_BTN)
        elif missing:
            self.text("n/a", (row.right - 40, yy + 4), self.small, WARN)
        return yy + 30

    def button_cell(self, label, on, srcs, focus_key, rect, area, over=False):
        s = self.screen
        has_sel = self.selected is not None and any(input_key(x) == input_key(self.selected) for x in srcs)
        # green like the bars only while this output is really being sent, gray otherwise
        sending = (self.out if self.kind == "vjoy" else self.xout).status(self.vid)[0] == "ok" and not over
        on_color = OUT_ON if sending else OUT_ON_IDLE
        bg = on_color if on else (WARN if over and srcs else (MAPPED_BG if srcs else CARD))
        chamfer(s, bg, rect, border_radius=2)
        if on and sending:
            add_glow(s, rect, OUT_ON, 0.45)
        if has_sel:
            chamfer(s, SELECT, rect, 1, border_radius=2)
            add_glow(s, rect, SELECT, 0.3)
        if self.focus == focus_key:
            chamfer(s, ACCENT, rect, 1, border_radius=2)
            self._focus_rect = rect.inflate(4, 4)
            self._focus_cut = 6  # the cell's chamfer (5) seen from 2 px outside
        lab = self.rendered(self.small, label, BG if on else (TEXT if srcs else DIM))
        s.blit(lab, lab.get_rect(center=rect.center))
        self.click_area(rect, lambda k=focus_key: self.toggle_focus(k), area)

    def axis_motion(self, focus_key):
        """The arrow icon (motion) of an output axis on the current tab, or None."""
        if focus_key[0] != "axes":
            return None
        name = self.axis_icons(self.kind, self.vid).get(focus_key[1])
        return OLD_ICON_NAMES.get(name, name)

    def axis_icons(self, kind, vid):
        """{axis: motion} of an output device, as the user picked them."""
        return self.cfg.get("icons", {}).get(kind, {}).get(str(vid), {})

    def uncentered(self):
        """Axes of the current tab shown filling from the left (a throttle, say) instead of from the centre."""
        return self.cfg.get("uncentered", {}).get(self.kind, {}).get(str(self.vid), [])

    def centered(self, key):
        return key not in self.uncentered()

    def toggle_centered(self, key):
        axes = [a for a in self.uncentered() if a != key]
        if self.centered(key):
            axes.append(key)
        self.cfg.setdefault("uncentered", {}).setdefault(self.kind, {})[str(self.vid)] = axes
        self.changed(f"{self.axis_label(key)}: " + ("shown with center" if self.centered(key) else "fills from the left"))

    def axis_label(self, key):
        return XBOX_AXIS_LABELS[key] if self.kind == "xbox" else AXIS_LABELS[key]

    def set_axis_icon(self, key, motion):
        icons = dict(self.axis_icons(self.kind, self.vid))
        if motion:
            icons[key] = motion
        else:
            icons.pop(key, None)
        self.cfg.setdefault("icons", {}).setdefault(self.kind, {})[str(self.vid)] = icons
        self.changed(f"Icon of {self.axis_label(key)}: " + (motion or "none"))

    def open_icon_menu(self, key, pos):
        cur = self.axis_motion(("axes", key))
        refresh_icons()  # pictures added to the folder since show up right away
        items = [(n, lambda n=n: self.set_axis_icon(key, n), True, n) for n in icon_files()]
        items.append(("No icon", lambda: self.set_axis_icon(key, None), True))
        items.append(("Open icon folder...", self.open_icon_folder, True))
        self.menu = {"pos": pos, "title": f"Icon of {self.axis_label(key)}", "items": items,
                     "current": cur or "No icon"}

    def open_icon_folder(self):
        os.makedirs(ICON_DIR, exist_ok=True)
        try:
            os.startfile(ICON_DIR)
            self.status = "Add your own pictures (PNG, SVG...) to the icon folder; they show up in this menu"
        except (AttributeError, OSError) as e:
            self.status = f"Icon folder: {ICON_DIR} ({e})"

    def overview_heading(self, title, x0, w, yy):
        self.section(title, x0, w, yy)
        return yy + 32

    def finish_scroll(self, key, yy, area):
        self.max_scroll[key] = max(0, yy + self.scroll[key] - area.bottom + 10)
        self.scroll[key] = min(self.scroll[key], self.max_scroll[key])
        self.screen.set_clip(None)

    def draw_vjoy_overview(self, x0, w, y):
        info = self.vinfo()
        area = self.overview_area(x0, w, y)
        self.screen.set_clip(area)
        yy = y + 4 - self.scroll["m"]
        out = self.cfg["vjoy"].get(str(self.vid), {"axes": {}, "buttons": {}, "povs": {}})
        live = self.outputs.get(self.vid, {"axes": {}, "buttons": {}, "povs": {}})

        yy = self.overview_heading("Axes", x0, w, yy)
        for a in [a for a in VJOY_AXES if info is None or a in info["axes"] or out["axes"].get(a)]:
            yy = self.overview_row(AXIS_LABELS[a], live["axes"].get(a, 0.0), out["axes"].get(a, []), ("axis",),
                                   lambda a=a: self.add_axis(a), ("axes", a), x0, w, yy, area,
                                   missing=info is not None and a not in info["axes"])
        yy = self.overview_heading("Buttons", x0, w, yy + 8)
        limit = info["buttons"] if info else 32
        used = [int(k) for k, v in out["buttons"].items() if v]
        cw, ch, gap = 38, 24, 4
        per_row = max(1, (w + gap) // (cw + gap))
        if per_row >= 8:
            per_row -= per_row % 4  # 8, 12, 16 per row: button counts come in multiples of 8
        cw = (w + gap) // per_row - gap  # cells fill the column width, like the rows above
        cells = [(str(n), live["buttons"].get(n, False), out["buttons"].get(str(n), []), ("buttons", str(n)), n > limit)
                 for n in range(1, max([limit] + used) + 1)]
        # then the POV hats, as four directions each, like the hats after the buttons on the left
        n_povs = info["povs"] if info else 4
        pov_ids = sorted(set(range(1, n_povs + 1)) | {int(k.partition("-")[0]) for k, v in out["povs"].items() if v})
        if pov_ids:
            cells += [None] * (-len(cells) % per_row)  # POVs start on a new row
        for n in pov_ids:
            for d in HAT_DIRS:
                key = pov_key(n, d)
                srcs = out["povs"].get(key, [])
                cells.append((f"{n}{HAT_ARROWS[d]}", any(self.inputs.read(x) for x in srcs), srcs, ("povs", key),
                              n > n_povs))
        for k, cell in enumerate(cells):
            r = pygame.Rect(x0 + (k % per_row) * (cw + gap), yy + (k // per_row) * (ch + gap), cw, ch)
            if cell:
                label, on, srcs, key, over = cell
                self.button_cell(label, on, srcs, key, r, area, over=over)
        yy = r.bottom + 10
        self.finish_scroll("m", yy, area)

    def draw_xbox_overview(self, x0, w, y):
        area = self.overview_area(x0, w, y)
        self.screen.set_clip(area)
        yy = y + 4 - self.scroll["m"]
        out = self.cfg.get("xbox", {}).get(str(self.vid), {"axes": {}, "buttons": {}, "povs": {}})
        live = self.xbox_outputs.get(self.vid, {"axes": {}, "buttons": {}})

        yy = self.overview_heading("Sticks and triggers", x0, w, yy)
        for a in XBOX_AXES:
            yy = self.overview_row(XBOX_AXIS_LABELS[a], live["axes"].get(a, 0.0), out["axes"].get(a, []), ("axis",),
                                   lambda a=a: self.add_axis(a), ("axes", a), x0, w, yy, area,
                                   trigger=a in XBOX_TRIGGERS)
        yy = self.overview_heading("Buttons", x0, w, yy + 8)
        cw, ch, gap = 56, 24, 4
        per_row = max(1, (w + gap) // (cw + gap))
        for k, b in enumerate(XBOX_BUTTONS):
            r = pygame.Rect(x0 + (k % per_row) * (cw + gap), yy + (k // per_row) * (ch + gap), cw, ch)
            self.button_cell(b, live["buttons"].get(b, False), out["buttons"].get(b, []), ("buttons", b), r, area)
        self.finish_scroll("m", r.bottom + 10, area)

    # ---- right column: the selected input, then everything about the focused output
    def draw_selected_panel(self, x0, w, y):
        """Only for a selected button or hat direction: where to map it. Axes and hats need no panel,
        their blue + Add buttons in the middle column already show where they can go."""
        sel = self.selected
        if sel is None or sel["kind"] not in ("button", "hatdir"):
            return y
        info = self.vinfo()
        name = self.target_name()
        per_row = max(1, (w + 6) // 58)
        sel_h = 60 if self.kind == "vjoy" else 60 + ((len(XBOX_BUTTONS) + per_row - 1) // per_row) * 34
        self.text("Selected:  " + self.describe(sel), (x0 + 4, y + 2), self.font, SELECT, max_w=w - 8)
        yy = y + 30
        if self.kind == "vjoy":
            self.text(f"Map to {name} button:", (x0 + 4, yy + 4), self.small, DIM)
            bx = x0 + 160
            self.button(pygame.Rect(bx, yy, 30, 28), "-",
                        lambda: setattr(self, "btn_target", max(1, self.btn_target - 1)))
            limit = info["buttons"] if info else 128
            over = self.btn_target > limit
            self.text(str(self.btn_target), (bx + 40, yy + 4), self.font, WARN if over else TEXT)
            self.button(pygame.Rect(bx + 74, yy, 30, 28), "+",
                        lambda: setattr(self, "btn_target", self.btn_target + 1))
            self.button(pygame.Rect(bx + 112, yy, 70, 28), "Map", self.add_button, enabled=not over,
                        color=None if over else SELECT_BTN)
            used = self.btn_target in self.used_buttons(self.vid)
            note = f"only {limit} buttons" if over else ("already used - both press it" if used else "free")
            self.text(note, (bx + 192, yy + 4), self.small, WARN if (over or used) else DIM, max_w=x0 + w - bx - 192)
        else:
            self.text(f"Map to {name} button:", (x0 + 4, yy), self.small, DIM)
            bw = (w - (per_row - 1) * 6) // per_row
            for k, b in enumerate(XBOX_BUTTONS):
                r = pygame.Rect(x0 + (k % per_row) * (bw + 6), yy + 22 + (k // per_row) * 34, bw, 28)
                on_it = any(input_key(x) == input_key(sel) for x in self.target_out()["buttons"].get(b, []))
                self.button(r, b, lambda b=b: self.add_xbox_button(b), active=on_it,
                            color=None if on_it else SELECT_BTN)
        return y + sel_h + 8

    def draw_details(self, x0, w, y):
        s = self.screen
        H = self.size()[1]
        y = self.draw_selected_panel(x0, w, y)
        area = pygame.Rect(x0 - 6, y, w + 12, H - 64 - y - 6)
        s.set_clip(area)
        yy = y + 4 - self.scroll["r"]
        f = self.focus
        if f is None:
            self.text("Click an output in the middle column to see and change its inputs.", (x0, yy + 4),
                      self.small, DIM, max_w=w)
            self.finish_scroll("r", yy + 30, area)
            return
        section, key = f
        top = yy - 8
        out = self.target_out() if str(self.vid) in self.cfg.get(self.kind, {}) else \
            {"axes": {}, "buttons": {}, "povs": {}}
        srcs = out[section].get(key, [])
        info = self.vinfo()
        xbox = self.kind == "xbox"
        name = self.target_name()

        if section == "axes":
            label = XBOX_AXIS_LABELS[key] if xbox else AXIS_LABELS[key]
            trig = xbox and key in XBOX_TRIGGERS
            live = (self.xbox_outputs if xbox else self.outputs).get(self.vid, {"axes": {}})["axes"].get(key, 0.0)
            missing = not xbox and info is not None and key not in info["axes"]
            title = f"{name} - {label}" + (" trigger" if trig else " axis")
            self.section(title, x0 + 8, w - 8, yy)
            motion = self.axis_motion(("axes", key))  # the arrow icon: click to change it
            note = self.rendered(self.small, motion or "Set icon", DIM)
            controls_w = 32 + note.get_width() + (0 if trig else 14 + 18 + self.small.size("Show with center")[0])
            if x0 + 8 + self.big.size(title.upper())[0] + 24 > x0 + w - controls_w:
                yy += 30  # too narrow for the title and the controls side by side: controls on their own line
            nx = x0 + w - note.get_width()
            s.blit(note, (nx, yy + 6))
            if motion:
                blit_icon(s, motion, (nx - 32, yy + 4))
            r = pygame.Rect(nx - 32, yy + 1, note.get_width() + 36, 28)
            self.click_area(r, lambda k=key, p=(nx - 32, yy + 30): self.open_icon_menu(k, p), area)
            if not trig:  # triggers always fill from the left
                on = self.centered(key)  # plain text with a small check box, like the icon picker
                txt = self.rendered(self.small, "Show with center", DIM)
                tx = r.x - 14 - txt.get_width()
                s.blit(txt, (tx, yy + 6))
                box = pygame.Rect(tx - 18, yy + 10, 11, 11)
                if on:
                    pygame.draw.rect(s, ACCENT, box, border_radius=2)
                else:
                    pygame.draw.rect(s, DIM, box, 1, border_radius=2)
                self.click_area(pygame.Rect(box.x - 4, yy + 1, r.x - box.x - 6, 28),
                                lambda k=key: self.toggle_centered(k), area)
            yy += 38
            src_h = self.axis_source_height(w - 14, trig)
            cx, cw = self.output_card(x0, w, yy, len(srcs), src_h, srcs, area)
            yy = self.output_row(label, live, srcs, "axis", lambda: self.add_axis(key), cx, cw, yy, area,
                                 trigger=trig, missing=missing, centered=self.centered(key))
            yy += FRAME_PAD - 2
            for i, src in enumerate(srcs):
                yy = self.axis_source_rows(src, cx, cw, yy, area, lambda i=i: self.remove("axes", key, i),
                                           trigger=trig)
        elif section == "povs":  # one direction of a vJoy POV hat: works like a button
            label = self.pov_label(key)
            on = any(self.inputs.read(x) for x in srcs)
            self.section(f"{name} - {label}", x0 + 8, w - 8, yy)
            yy += 38
            cx, cw = self.output_card(x0, w, yy, len(srcs), 28, srcs, area)
            yy = self.output_row(label, 0.0, srcs, ("button", "hatdir"), lambda: self.add_pov_dir(key), cx, cw, yy,
                                 area, button_on=on,
                                 missing=info is not None and int(key.partition("-")[0]) > info["povs"])
            yy += FRAME_PAD - 2
            for i, src in enumerate(srcs):
                self.select_frame(src, pygame.Rect(cx, yy - 2, cw, 24))
                self.source_label(src, pygame.Rect(cx + 4, yy - 2, cw - 80, 26), "+ ", cx + 16, cw - 100)
                self.button(pygame.Rect(cx + cw - 70, yy, 70, 22), "Remove",
                            lambda i=i: self.remove("povs", key, i), clip=area)
                yy += 28 + SRC_GAP
        else:  # a button
            label = key if xbox else f"Button {key}"
            live = (self.xbox_outputs if xbox else self.outputs).get(self.vid, {"buttons": {}})["buttons"]
            on = live.get(key if xbox else int(key), False)
            if xbox:
                add_fn = lambda: self.add_xbox_button(key)
            else:
                add_fn = lambda: (setattr(self, "btn_target", int(key)), self.add_button())
            self.section(f"{name} - {label}", x0 + 8, w - 8, yy)
            yy += 38
            cx, cw = self.output_card(x0, w, yy, len(srcs), 28, srcs, area)
            yy = self.output_row(label, 0.0, srcs, ("button", "hatdir"), add_fn, cx, cw, yy, area, button_on=on,
                                 missing=not xbox and info is not None and int(key) > info["buttons"])
            yy += FRAME_PAD - 2
            for i, src in enumerate(srcs):
                self.select_frame(src, pygame.Rect(cx, yy - 2, cw, 24))
                self.source_label(src, pygame.Rect(cx + 4, yy - 2, cw - 80, 26), "+ ", cx + 16, cw - 100)
                self.button(pygame.Rect(cx + cw - 70, yy, 70, 22), "Remove",
                            lambda i=i: self.remove("buttons", key, i), clip=area)
                yy += 28 + SRC_GAP
        if not srcs:
            self.text("Nothing mapped here yet. Select an input on the left and click + Add.", (x0, yy + 14),
                      self.small, DIM, max_w=w)
            yy += 40
        bt, bb = max(area.top, top), min(area.bottom, yy + 2)
        self._details_box = (bt, bb, x0 + w + 9) if bb - bt > 20 else None
        self.finish_scroll("r", yy + 10, area)

    def draw_bottom(self, x0, w):
        H = self.size()[1]
        self.button(pygame.Rect(x0, H - 52, 110, 36), "Save", self.save, active=self.dirty)
        self.button(pygame.Rect(x0 + 120, H - 52, 110, 36), "Import...", self.do_import)
        self.button(pygame.Rect(x0 + 240, H - 52, 110, 36), "Export...", self.do_export)
        self.text(self.status, (x0 + 364, H - 44), self.small, HOT if self.dirty else DIM, max_w=w - 364)

    def output_card(self, x0, w, yy, n_srcs, src_h, srcs, area):
        """Where the output and its inputs go (the focus shape is their background). Returns (x, w)."""
        return x0 + 8, w - 14

    def output_row(self, label, v, srcs, accepts, add_fn, x0, w, yy, area, trigger=False,
                   missing=False, button_on=None, centered=True):
        """One output (axis / button / POV direction): live preview plus '+ Add' for the selected input."""
        s = self.screen
        sel = self.selected
        accepts = accepts if isinstance(accepts, tuple) else (accepts,)
        ok = sel is not None and sel["kind"] in accepts and not missing
        has_sel = sel is not None and any(input_key(x) == input_key(sel) for x in srcs)
        already = ok and has_sel
        # green = this output is really being sent right now (output on, device connected, inputs mapped)
        sending = (self.out if self.kind == "vjoy" else self.xout).status(self.vid)[0] == "ok"
        bar_color = BAR_GOOD if (sending and srcs and not missing) else BAR_GRAY
        if ok and not already:  # tint rows the selected input can be added to
            chamfer(s, ADD_TINT, pygame.Rect(x0 - 4, yy - 2, w + 8, 28), border_radius=3)
        self.text(label, (x0, yy + 2), self.font, WARN if missing else (TEXT if srcs else DIM), max_w=90)
        bar = pygame.Rect(x0 + 96, yy + 8, w - 96 - 150, 12)
        if button_on is not None:
            self.text("pressed" if button_on else "released", (bar.x, yy + 3), self.small, HOT if button_on else DIM)
        else:
            draw_axis_bar(s, bar, v, bar_color, trigger, centered)
            self.text(f"{v:+.2f}", (bar.right + 8, yy + 3), self.small, DIM)
        if ok:
            self.button(pygame.Rect(x0 + w - 78, yy, 78, 24), "Added" if already else "+ Add", add_fn,
                        enabled=not already, clip=area, color=None if already else SELECT_BTN)
        elif missing:
            self.text("not on this vJoy", (x0 + w - 110, yy + 3), self.small, WARN)
        return yy + 30

    def axis_specs(self, src, trigger):
        specs = [
            (70, "Inverted" if src.get("invert") else "Invert", lambda s_=src: self.toggle_invert(s_),
             bool(src.get("invert"))),
            (146, "Curve: " + curve_label(src.get("curve")), lambda s_=src: self.toggle_curve_editor(s_),
             self.curve_open is src and src is not None),
            (64, f"DZ {int(src.get('deadzone', 0) * 100)}%", lambda s_=src: self.cycle_deadzone(s_), False),
        ]  # In / Out are in the curve editor
        return specs

    def axis_setting_lines(self, w, trigger):
        """How many lines the settings buttons need at this width (they wrap in a narrow column)."""
        x, lines = 16, 1
        for bw, *_ in self.axis_specs({}, trigger):
            if x + bw > w and x > 16:
                x, lines = 16, lines + 1
            x += bw + 6
        return lines

    def axis_source_height(self, w, trigger):
        return 26 + 30 * self.axis_setting_lines(w, trigger) + 2

    def axis_source_rows(self, src, x0, w, yy, area, remove_fn, trigger=False):
        """One input on an axis: its name, then its settings (wrapping if needed). Returns the new y."""
        top = yy
        editor = self.curve_open is src
        bottom = top + self.axis_source_height(w, trigger) - 8  # the last settings button's bottom edge
        if editor:
            bottom += self.curve_editor_height(w, trigger) + 2  # ... or the editor's last row
        self.select_frame(src, pygame.Rect(x0, top - 2, w, bottom - (top - 2)))
        bw = max(80, min(170, w - 330))  # live input bar, white like on the left
        self.source_label(src, pygame.Rect(x0 + 4, yy - 2, w - 80, 26), "+ ", x0 + 16, w - 110 - bw)
        self.input_bar(src, pygame.Rect(x0 + w - 80 - bw, yy + 7, bw, 10))
        self.button(pygame.Rect(x0 + w - 70, yy, 70, 22), "Remove", remove_fn, clip=area)
        yy += 26
        x = x0 + 16
        for bw, label, fn, active in self.axis_specs(src, trigger):
            if x + bw > x0 + w and x > x0 + 16:
                x = x0 + 16
                yy += 30
            r = pygame.Rect(x, yy, bw, 24)
            if label.startswith("Curve: "):  # a little curve symbol, then the curve's name
                self.button(r, "", fn, active=active, clip=area)
                curve_glyph(self.screen, pygame.Rect(r.x + 10, r.y + 5, 18, 14), src,
                            TEXT if active else ACCENT)
                self.text(label, (r.x + 36, r.y + 4), self.small, TEXT)
                ax, ay = r.right - 13, r.centery  # small arrow: down while open, right while closed
                pygame.draw.polygon(self.screen, DIM, [(ax - 4, ay - 2), (ax + 4, ay - 2), (ax, ay + 3)] if active
                                    else [(ax - 2, ay - 4), (ax + 3, ay), (ax - 2, ay + 4)])
            else:
                self.button(r, label, fn, active=active, clip=area)
            x += bw + 6
        yy += 32
        if editor:
            yy = self.curve_editor(src, x0, w, yy, area, trigger)
        return yy + SRC_GAP

    def curve_editor_height(self, w, trigger=False):
        return max(self.curve_graph_size(w), 224) + 12 + (30 if trigger else 60)

    @staticmethod
    def curve_graph_size(w):
        return max(150, min(240, w - 16 - 160))

    def curve_editor(self, src, x0, w, yy, area, trigger=False):
        """The open curve of one input: a graph with its live value, presets, points to drag, and In / Out."""
        s = self.screen
        gs = self.curve_graph_size(w)
        g = pygame.Rect(x0 + 16, yy, gs, gs)
        self._curve_graph = g
        curve = src.get("curve")
        custom = bool(curve) and "preset" not in curve and curve.get("type") != "bezier" and \
            len(curve.get("points") or []) >= 2
        chamfer(s, BAR_BG, g.inflate(8, 8), border_radius=4)
        for q in (0.25, 0.75):  # quarter lines, then the middle cross, then straight 1:1 for comparison
            pygame.draw.line(s, CARD_LINE, (g.x + q * g.w, g.y), (g.x + q * g.w, g.bottom - 1))
            pygame.draw.line(s, CARD_LINE, (g.x, g.y + q * g.h), (g.right - 1, g.y + q * g.h))
        pygame.draw.line(s, TICK, (g.centerx, g.y), (g.centerx, g.bottom - 1))
        pygame.draw.line(s, TICK, (g.x, g.centery), (g.right - 1, g.centery))
        surf, pad = aa_lines(g.size, [(0, g.h), (g.w, 0)], CARD_EDGE, 1.3)
        s.blit(surf, (g.x - pad, g.y - pad))
        line = [self.curve_to_graph(pygame.Rect(0, 0, g.w, g.h), x, apply_curve(x, curve))
                for x in (-1 + 2 * i / 120 for i in range(121))]
        surf, pad = aa_lines(g.size, line, ACCENT, 2.2)
        s.blit(surf, (g.x - pad, g.y - pad))
        ranged = src.get("range", "full") != "full" or src.get("out_half") is not None
        sending = (self.out if self.kind == "vjoy" else self.xout).status(self.vid)[0] == "ok"
        out_color = BAR_GOOD if sending else BAR_GRAY  # green: what is sent (gray if nothing is sent)
        if ranged:  # In / Out change what is sent: show that as a second, green line
            sent = [self.curve_to_graph(pygame.Rect(0, 0, g.w, g.h), x, apply_ranges(apply_curve(x, curve), src))
                    for x in (-1 + 2 * i / 120 for i in range(121))]
            surf, pad = aa_lines(g.size, sent, blend(out_color, BAR_BG, 0.25), 1.8)
            s.blit(surf, (g.x - pad, g.y - pad))

        v = self.inputs.curve_input(src)  # live: where the input is on the curve right now
        if v is not None:
            # white for the input (like the input bars), green for what is sent
            out = apply_ranges(apply_curve(v, curve), src)
            px, py = self.curve_to_graph(g, v, out)
            pygame.draw.line(s, blend(BAR_IN, BAR_BG, 0.45), (px, g.bottom - 1), (px, py))
            pygame.draw.line(s, blend(out_color, BAR_BG, 0.35), (g.x, py), (px, py))
            aa_disc(s, (px, py), 5, out_color, BAR_BG, 2)

        mouse = self.mouse_pos()
        hot = self.curve_point_at(curve, g, mouse) if custom else None
        if custom:
            for i, (x, y) in enumerate(curve["points"]):
                p = self.curve_to_graph(g, x, y)
                aa_disc(s, p, 5 if i == hot else 4, HOT if i == hot else ACCENT, BG, 2)
        visible = g.inflate(12, 12).clip(area)
        if visible.w > 0 and visible.h > 0:
            self.hits.append((visible, lambda s_=src: self.curve_press(s_)))
            self.rhits.append((visible, lambda pos, s_=src: self.curve_remove(s_, pos)))
            if hot is not None and visible.collidepoint(mouse) and not (self.menu or self.calib or self.quit_dialog):
                self._hovering = True

        # the right side: presets, custom, mirror, and the live numbers
        rx = g.right + 20
        bw = min(140, x0 + w - rx)
        by = yy - 4
        cur = curve_label(curve)
        for name, _ in PRESET_CURVES + [("Custom", None)]:
            fn = (lambda s_=src: self.make_curve_custom(s_)) if name == "Custom" else \
                (lambda s_=src, n=name: self.set_curve_preset(s_, n))
            self.button(pygame.Rect(rx, by, bw, 24), name, fn, active=cur == name, clip=area)
            by += 28
        if custom:  # mirror: one half follows the other (the same curve both ways)
            on = bool(curve.get("mirror"))
            box = pygame.Rect(rx + 4, by + 9, 11, 11)
            if on:
                pygame.draw.rect(s, ACCENT, box, border_radius=2)
            else:
                pygame.draw.rect(s, DIM, box, 1, border_radius=2)
            self.text("Mirror", (box.right + 8, by + 4), self.small, DIM)
            self.click_area(pygame.Rect(rx, by + 2, bw, 24), lambda s_=src: self.toggle_curve_mirror(s_), area)
        by += 30
        if v is not None:
            self.text(f"in {v:+.2f}   out {apply_ranges(apply_curve(v, curve), src):+.2f}", (rx + 4, by + 2),
                      self.small, DIM,
                      max_w=x0 + w - rx)
        ry = yy + max(gs, 224) + 12
        # which half of the input to use, and which half of the output to send to (triggers: 0..1 already)
        rows = [("Input", [("Full", "full"), ("+ half", "pos"), ("- half", "neg")], src.get("range", "full"),
                 lambda s_, v_: self.set_range(s_, v_))]
        if not trigger:
            rows.append(("Output", [("Full", None), ("+ half", "pos"), ("- half", "neg")], src.get("out_half"),
                         lambda s_, v_: self.set_out_half(s_, v_)))
        for title, options, current, fn in rows:
            self.text(title, (g.x, ry + 4), self.small, DIM)
            bx = g.x + 62
            for label, value in options:
                self.button(pygame.Rect(bx, ry, 66, 24), label, lambda s_=src, v_=value, f=fn: f(s_, v_),
                            active=current == value, clip=area)
                bx += 70
            ry += 30
        return ry

    # ------------------------------------------------------------ overlays (drawn last, catch all clicks)
    def draw_overlay(self):
        if self.calib:
            self.draw_calibration()
        elif self.menu:
            self.draw_menu()
        if self.quit_dialog:  # on top of everything
            self.draw_quit_dialog()

    def quit_save(self):
        self.save()
        if self.dirty:  # saving failed: stay open, the status line says why
            self.quit_dialog = False
        else:
            self.quit_now = True

    def quit_discard(self):
        self.quit_now = True

    def draw_quit_dialog(self):
        s = self.screen
        W, H = self.size()
        self.hits.append((pygame.Rect(0, 0, W, H), lambda: None))  # modal: block clicks behind it
        dim = pygame.Surface((W, H), pygame.SRCALPHA)
        dim.fill((0, 0, 0, 150))
        s.blit(dim, (0, 0))
        dw, dh = 520, 170
        box = pygame.Rect((W - dw) // 2, (H - dh) // 2, dw, dh)
        chamfer(s, PANEL, box, border_radius=8)
        chamfer(s, CARD_EDGE, box, 1, border_radius=8)
        x, y = box.x + 22, box.y + 18
        self.text("Unsaved changes", (x, y), self.big)
        self.text("Your mappings changed since the last save. Save them before closing?",
                  (x, y + 38), self.small, DIM, max_w=dw - 44)
        bh, by = 32, box.bottom - 52
        self.button(pygame.Rect(box.right - 22 - 130, by, 130, bh), "Save and close", self.quit_save,
                    color=SELECT_BTN)
        self.button(pygame.Rect(box.right - 22 - 130 - 10 - 120, by, 120, bh), "Don't save", self.quit_discard,
                    color=(92, 42, 38))
        self.button(pygame.Rect(x, by, 90, bh), "Cancel", lambda: setattr(self, "quit_dialog", False))

    def draw_menu(self):
        s = self.screen
        W, H = self.size()
        items = self.menu["items"]
        title = self.menu.get("title")
        ih = 28
        th = 26 if title else 0
        icon_w = 34 if any(len(it) > 3 for it in items) else 0  # items may carry an arrow icon
        widths = [self.small.size(it[0])[0] + icon_w for it in items] + ([self.small.size(title)[0]] if title else [])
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
        for n, (label, fn, enabled, *icon) in enumerate(items):
            r = pygame.Rect(x + 4, y + 4 + th + n * ih, mw - 8, ih)
            if enabled and r.collidepoint(mouse):
                chamfer(s, BUTTON_ACTIVE, r, border_radius=4)
            elif label == self.menu.get("current"):
                chamfer(s, BUTTON, r, border_radius=4)
            if icon:
                blit_icon(s, icon[0], (r.x + 8, r.y + 4))
            current = label == self.menu.get("current")
            self.text(label, (r.x + 10 + icon_w, r.y + 5), self.small,
                      ACCENT if current else ((WARN if label == "Delete" else TEXT) if enabled else DIM))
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
        draw_bar(s, bar, max(-1.0, min(1.0, v / scale)), BAR_IN)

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
        draw_bar(s, bar2, res, BAR_GOOD if cal else BAR_GRAY)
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

    def xbox_configured(self, pid):
        """True if Xbox pad <pid> has at least one mapping."""
        out = self.cfg.get("xbox", {}).get(str(pid), {})
        return any(srcs for sec in ("axes", "buttons", "povs") for srcs in out.get(sec, {}).values())

    def set_vid(self, vid, kind="vjoy"):
        if (kind, vid) != (self.kind, self.vid):
            self.focus = None
            if self.kind == "xbox" and self.vid != 1 and not self.xbox_configured(self.vid):
                self.cfg.get("xbox", {}).pop(str(self.vid), None)  # leaving a new pad unused: it goes away
        self.kind = kind
        self.vid = vid
        self.scroll["m"] = self.scroll["r"] = 0
        if self.focus is None and self.selected:
            self.focus = self.first_output_with(self.selected)
        if kind == "vjoy" and self.selected and self.selected["kind"] in ("button", "hatdir"):
            self.btn_target = self.next_free_button(vid)

    # ------------------------------------------------------------ main loop
    def draw_frame(self, now):
        self._hovering = self._in_overlay = False
        self.hits = []
        self.rhits = []
        GLOWS.clear()
        self.screen.fill(BG)
        W, H = self.size()
        logo = logo_outline(max(240, min(520, int(H * 0.55))))
        if logo:  # faint watermark in the bottom right corner, under everything else
            self.screen.blit(logo, (W - logo.get_width() - 6, H - logo.get_height() - 6))
        self.draw_inputs(now)
        self.draw_outputs(now)
        if getattr(self, "_link_changed", False) and not getattr(self, "_redrawing", False):
            self._redrawing = True  # the focus shape moved: draw again so its background is under it
            try:
                return self.draw_frame(now)
            finally:
                self._redrawing = False
        apply_glow(self.screen)
        self._in_overlay = True  # hover only on the dialog / menu, not on what is behind it
        try:
            self.draw_overlay()
        finally:
            self._in_overlay = False
        cursor = pygame.SYSTEM_CURSOR_HAND if self._hovering else pygame.SYSTEM_CURSOR_ARROW
        if cursor != getattr(self, "_cursor", None):
            self._cursor = cursor
            try:
                pygame.mouse.set_cursor(cursor)
            except pygame.error:
                pass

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
                    if self.dirty:
                        self.quit_dialog = True  # ask: save, discard or stay
                        self.menu = None
                    else:
                        running = False
                elif self.inputs.handle_event(e):
                    pass
                elif e.type == pygame.MOUSEWHEEL:
                    mx = pygame.mouse.get_pos()[0]
                    side = "l" if mx < self.left_w() else ("m" if mx < self.columns()[2] - COL_GAP // 2 else "r")
                    self.scroll[side] = max(0, min(self.max_scroll[side], self.scroll[side] - e.y * 50))
                elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                    clicks.append(e.pos)
                elif e.type == pygame.MOUSEBUTTONUP and e.button == 1:
                    self.drag = None
                elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 3:
                    rclicks.append(e.pos)
                elif e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE:
                    if self.quit_dialog:
                        self.quit_dialog = False
                    else:
                        self.menu = None
                        self.calib = None
                elif e.type == pygame.WINDOWMINIMIZED:
                    self.minimized = True
                elif e.type in (pygame.WINDOWRESTORED, pygame.WINDOWMAXIMIZED, pygame.WINDOWSHOWN):
                    self.minimized = False
                elif e.type == pygame.VIDEORESIZE and (e.w < self.min_size[0] or e.h < self.min_size[1]):
                    self.screen = pygame.display.set_mode((max(e.w, self.min_size[0]), max(e.h, self.min_size[1])),
                                                          pygame.RESIZABLE)

            self.inputs.poll()
            self.outputs = compute_outputs(self.cfg, self.inputs)
            self.out.write(self.outputs)
            self.xbox_outputs = compute_xbox(self.cfg, self.inputs)
            self.xout.write(self.xbox_outputs)
            if self.calib:
                self.update_calibration()  # catch the ends between frames too
            if self.drag:
                if pygame.mouse.get_pressed()[0]:
                    self.drag(pygame.mouse.get_pos())
                else:
                    self.drag = None

            if not self.minimized and now - last_draw >= DRAW_INTERVAL:
                last_draw = now
                self.draw_frame(now)
                # Clicks are handled after drawing, so hits / rhits describe exactly what is on screen now.
                # Search from the end: what was drawn last is on top (menus, dialogs) and gets the click.
                for pos in clicks:
                    for rect, fn in reversed(self.hits):
                        if rect.collidepoint(pos):
                            fn()
                            break
                for pos in rclicks:
                    if self.calib or self.quit_dialog:
                        break
                    self.menu = None
                    for rect, fn in reversed(self.rhits):
                        if rect.collidepoint(pos):
                            fn(pos)
                            break
                clicks = []
                rclicks = []
                if self.quit_now:
                    break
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
