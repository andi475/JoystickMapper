"""Core of the joystick mapper: config, input devices (joysticks + raw SpaceNavigator),
response curves, and writing to vJoy. Used by mapper_ui.py and mapper_run.py."""
import json
import math
import os
import time

os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")  # read joysticks without focus
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import hid
import pygame

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "mapper_config.json")

VJOY_AXES = ["x", "y", "z", "rx", "ry", "rz", "sl0", "sl1"]
VJOY_USAGES = {name: 0x30 + i for i, name in enumerate(VJOY_AXES)}
AXIS_LABELS = {"x": "X", "y": "Y", "z": "Z", "rx": "RX", "ry": "RY", "rz": "RZ", "sl0": "SL0", "sl1": "SL1"}
MAX_VJOY_ID = 16
# GetVJDStatus() results we care about (vJoy's VjdStat enum: 0 owned, 1 free, 2 busy, 3 missing)
VJD_STAT_BUSY = 2     # opened by another program
VJD_STAT_MISS = 3     # not enabled in Configure vJoy

SPACENAV_ID = "SpaceNavigator"
SPACENAV_AXES = ["X", "Y", "Z", "RX", "RY", "RZ"]
SPACENAV_VENDORS = (0x046D, 0x256F)
# vJoy outputs, the SpaceNavigator's broken DirectInput view (read raw instead), the 3Dconnexion emulator,
# and our own virtual Xbox pads (note: this also hides a real Xbox 360 pad, which has the same name)
HIDDEN_NAME_PARTS = ("vjoy", "spacenavigator", "space navigator", "spacemouse", "kmj emulator",
                     "xbox 360 controller")

HAT_DIRS = {"up": (0, 1), "right": (1, 0), "down": (0, -1), "left": (-1, 0)}
HAT_ARROWS = {"up": "↑", "right": "→", "down": "↓", "left": "←"}
# exponents: above 1 = calmer around the center, below 1 = more sensitive around the center
PRESET_CURVES = [("Linear", None), ("Soft", 1.6), ("Softer", 2.2), ("Hard", 0.75), ("Harder", 0.55)]
DEADZONES = [0.0, 0.02, 0.05, 0.10]

# Virtual Xbox 360 controller (XInput) via ViGEmBus + vgamepad
XBOX_AXES = ["lx", "ly", "rx", "ry", "lt", "rt"]
XBOX_AXIS_LABELS = {"lx": "LS X", "ly": "LS Y", "rx": "RS X", "ry": "RS Y", "lt": "LT", "rt": "RT"}
XBOX_TRIGGERS = ("lt", "rt")
XBOX_BUTTONS = ["A", "B", "X", "Y", "LB", "RB", "LT", "RT", "BACK", "START", "LS", "RS", "GUIDE",
                "UP", "DOWN", "LEFT", "RIGHT"]
XBOX_XUSB = {"A": "A", "B": "B", "X": "X", "Y": "Y", "LB": "LEFT_SHOULDER", "RB": "RIGHT_SHOULDER",
             "BACK": "BACK", "START": "START", "LS": "LEFT_THUMB", "RS": "RIGHT_THUMB", "GUIDE": "GUIDE",
             "UP": "DPAD_UP", "DOWN": "DPAD_DOWN", "LEFT": "DPAD_LEFT", "RIGHT": "DPAD_RIGHT"}
# Which part of the INPUT axis is used; the chosen half is stretched to the full -1..1 range
IN_RANGES = ["full", "pos", "neg"]
IN_RANGE_LABELS = {"full": "In: full", "pos": "In: + half", "neg": "In: - half"}
MAX_XBOX = 4
# Squeeze a whole input axis into one half of the output axis (e.g. full throttle travel -> forward only)
OUT_HALVES = [None, "pos", "neg"]
OUT_HALF_LABELS = {None: "Out: full", "pos": "Out: + half", "neg": "Out: - half"}


# ---------------------------------------------------------------- config
def default_config():
    # calibration: {device id: {axis index (str): {"min", "max", optional "center"}}} in raw -1..1 units
    # icons: {"vjoy"/"xbox": {id: {axis: icon name}}}, the icons shown next to output axes (editor only)
    # uncentered: {"vjoy"/"xbox": {id: [axis, ...]}}, output axes the editor shows filling from the left
    return {"version": 3, "spacenav": {"max_raw": 350, "deadzone": 15}, "calibration": {}, "vjoy": {}, "xbox": {},
            "icons": {}, "uncentered": {}}


def load_config(path=CONFIG_PATH):
    cfg = default_config()
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        cfg["spacenav"].update(data.get("spacenav", {}))
        cfg["calibration"] = data.get("calibration", {})
        cfg["vjoy"] = data.get("vjoy", {})
        cfg["xbox"] = data.get("xbox", {})
        icons = data.get("icons", {})
        if any(k not in ("vjoy", "xbox") for k in icons):  # first version: {vJoy id: {...}}
            icons = {"vjoy": icons}
        cfg["icons"] = icons
        cfg["uncentered"] = data.get("uncentered", {})
    for out in list(cfg["vjoy"].values()) + list(cfg["xbox"].values()):
        for section in ("axes", "buttons", "povs"):
            out.setdefault(section, {})
    hats_as_buttons(cfg)
    return cfg


XBOX_DPAD = {"up": "UP", "right": "RIGHT", "down": "DOWN", "left": "LEFT"}


def pov_key(n, d):
    """Config key of one direction of a vJoy POV hat, e.g. "1-up"."""
    return f"{n}-{d}"


def hats_as_buttons(cfg):
    """Hats and D-pads are four buttons everywhere. Converts mappings of a whole hat (older configs,
    Gremlin profiles) into one mapping per direction: vJoy POV n -> "n-up" ... "n-left", Xbox D-pad ->
    the UP/RIGHT/DOWN/LEFT buttons. Returns the number of converted hat mappings."""
    converted = 0
    for kind, _, out in all_outputs(cfg):
        povs = out.setdefault("povs", {})
        for key in list(povs):
            if "-" in key:
                continue  # already one direction
            srcs = povs.pop(key)
            for src in srcs:
                if src.get("kind") != "hat":
                    continue
                converted += 1
                for d in HAT_DIRS:
                    new = {"dev": src["dev"], "kind": "hatdir", "index": src["index"], "dir": d}
                    if kind == "xbox":
                        target = out.setdefault("buttons", {}).setdefault(XBOX_DPAD[d], [])
                    else:
                        target = povs.setdefault(pov_key(key, d), [])
                    if all(input_key(x) != input_key(new) for x in target):
                        target.append(new)
    cfg["version"] = 3
    return converted


def save_config(cfg, path=CONFIG_PATH):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    os.replace(tmp, path)


def vjoy_out(cfg, vid):
    """The config entry of vJoy device vid. Note: creates an empty entry if there is none yet, so just
    looking at an output adds it to the config (saved with the next save)."""
    return cfg["vjoy"].setdefault(str(vid), {"axes": {}, "buttons": {}, "povs": {}})


def xbox_out(cfg, pid):
    """Like vjoy_out(), for virtual Xbox pad pid (also creates the entry)."""
    return cfg.setdefault("xbox", {}).setdefault(str(pid), {"axes": {}, "buttons": {}, "povs": {}})


def all_outputs(cfg):
    """Yields (kind, id, out) for every vJoy and Xbox output in the config."""
    for vid, out in cfg["vjoy"].items():
        yield "vjoy", int(vid), out
    for pid, out in cfg.get("xbox", {}).items():
        yield "xbox", int(pid), out


def input_key(src):
    return (src["dev"], src["kind"], src["index"], src.get("dir"))


# ---------------------------------------------------------------- curves
def _bez(a, b, c, d, t):
    u = 1 - t
    return u * u * u * a + 3 * u * u * t * b + 3 * u * t * t * c + t * t * t * d


def _bezier_eval(pts, x):
    """y at x on a chain of cubic Bezier segments (p0 c1 c2 p1 c1 c2 p2 ...). A Bezier is defined by a
    parameter t, not by x, so t is found by bisection: that assumes x only grows along each segment."""
    if x <= pts[0][0]:
        return pts[0][1]
    for s in range(0, len(pts) - 1, 3):
        p0, p1, p2, p3 = pts[s:s + 4]
        if x <= p3[0] or s + 4 >= len(pts):
            lo, hi = 0.0, 1.0
            for _ in range(30):
                t = (lo + hi) / 2
                if _bez(p0[0], p1[0], p2[0], p3[0], t) < x:
                    lo = t
                else:
                    hi = t
            return _bez(p0[1], p1[1], p2[1], p3[1], (lo + hi) / 2)
    return pts[-1][1]


def _linear_eval(pts, x):
    pts = sorted(pts)
    if x <= pts[0][0]:
        return pts[0][1]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x <= x1:
            return y0 if x1 == x0 else y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return pts[-1][1]


def apply_curve(v, curve):
    """Bend an axis value v (-1..1) with a response curve. curve is one of:
      None / {}                                  -> unchanged (linear)
      {"preset": "Soft"}                         -> sign(v) * |v| ** exponent, see PRESET_CURVES
      {"type": "linear", "points": [[x, y], ...]} -> straight lines between the points (the editor's custom curves)
      {"type": "bezier", "points": [...]}       -> Bezier chain, 3n+1 points (from Gremlin imports)
    "mirror": true on a custom curve only matters for editing (the points are kept symmetric)."""
    if not curve:
        return v
    if "preset" in curve:
        exp = dict(PRESET_CURVES).get(curve["preset"])
        return math.copysign(abs(v) ** exp, v) if exp else v
    pts = curve.get("points") or []
    if curve.get("type") == "bezier" and len(pts) >= 4 and (len(pts) - 1) % 3 == 0:
        return max(-1.0, min(1.0, _bezier_eval(pts, v)))
    if len(pts) >= 2:
        return max(-1.0, min(1.0, _linear_eval(pts, v)))
    return v


def apply_ranges(v, src):
    """After the curve: use only one half of the input (In), and / or send to only one half of the output (Out)."""
    rng = src.get("range", "full")
    if rng == "pos":     # only 0..+1 of the input, stretched to -1..1
        v = 2.0 * max(0.0, v) - 1.0
    elif rng == "neg":   # only 0..-1 of the input (as magnitude), stretched to -1..1
        v = 2.0 * max(0.0, -v) - 1.0
    half = src.get("out_half")
    if half == "pos":    # -1..1 -> 0..1
        v = (v + 1.0) / 2.0
    elif half == "neg":  # -1..1 -> 0..-1
        v = -(v + 1.0) / 2.0
    return v


def curve_label(curve):
    if not curve:
        return "Linear"
    if "preset" in curve:  # an unknown preset works as Linear
        return curve["preset"] if curve["preset"] in dict(PRESET_CURVES) else "Linear"
    return "Custom"


def curve_points(curve, n=7):
    """Editable points (sorted, x from -1 to 1) that follow a curve: its own if it has straight-line points."""
    pts = (curve or {}).get("points") or []
    if curve and curve.get("type") != "bezier" and "preset" not in curve and len(pts) >= 2:
        return [[float(x), float(y)] for x, y in sorted(pts)]
    if not curve:
        n = 5
    return [[round(x, 4), round(apply_curve(x, curve), 4)] for x in (-1 + 2 * i / (n - 1) for i in range(n))]


# ---------------------------------------------------------------- calibration
def apply_calibration(v, cal):
    """Maps a raw axis value to -1..1 using the recorded ends (and center, if the axis has one)."""
    if not cal:
        return max(-1.0, min(1.0, v))
    lo, hi = cal["min"], cal["max"]
    c = cal.get("center")
    if c is None:  # throttle/slider: straight line from min to max
        out = -1.0 + 2.0 * (v - lo) / (hi - lo) if hi > lo else 0.0
    elif v >= c:
        out = (v - c) / (hi - c) if hi > c else 0.0
    else:
        out = (v - c) / (c - lo) if c > lo else 0.0
    return max(-1.0, min(1.0, out))


# ---------------------------------------------------------------- input devices
class JoyDevice:
    """A normal joystick/throttle read through pygame (SDL)."""

    def __init__(self, dev_id, joy):
        self.id = dev_id
        self.joy = joy
        self.name = joy.get_name()
        self.connected = True
        self.error = None
        self.num_axes = joy.get_numaxes()
        self.num_buttons = joy.get_numbuttons()
        self.num_hats = joy.get_numhats()

    def axis(self, i):
        return self.joy.get_axis(i) if i < self.num_axes else 0.0

    raw_axis = axis  # uncalibrated value, used while calibrating

    def button(self, i):
        return bool(self.joy.get_button(i)) if i < self.num_buttons else False

    def hat(self, i):
        return tuple(self.joy.get_hat(i)) if i < self.num_hats else (0, 0)

    def axis_label(self, i):
        return f"Axis {i + 1}"


def find_spacenav():
    devices = hid.enumerate()
    for d in devices:
        if d["vendor_id"] in SPACENAV_VENDORS and d.get("usage_page") == 0x01 and d.get("usage") == 0x08:
            return d
    for d in devices:
        if d["vendor_id"] in SPACENAV_VENDORS and "space" in (d.get("product_string") or "").lower():
            return d
    return None


def _s16(lo, hi):
    v = lo | (hi << 8)
    return v - 65536 if v > 32767 else v


class SpaceNavDevice:
    """3Dconnexion SpaceNavigator read as raw HID (DirectInput gives accumulated values)."""
    id = SPACENAV_ID
    num_axes = 6
    num_buttons = 2
    num_hats = 0

    def __init__(self, cfg):
        self.cfg = cfg
        self.dev = None
        self.raw = [0] * 6
        self.buttons = 0
        self.name = "SpaceNavigator"
        self.connected = False
        self.error = "not found"
        self._next_try = 0.0
        self.try_open()

    def try_open(self):
        self._next_try = time.monotonic() + 2.0
        info = find_spacenav()
        if info is None:
            self.error = "not found"
            return
        try:
            d = hid.device()
            d.open_path(info["path"])
            d.set_nonblocking(1)
        except (OSError, IOError) as e:
            self.error = f"could not open: {e}"
            return
        self.dev = d
        self.connected = True
        self.error = None
        self.name = info.get("product_string") or "SpaceNavigator"

    def _lost(self):
        try:
            self.dev.close()
        except Exception:
            pass
        self.dev = None
        self.connected = False
        self.error = "disconnected"
        self.raw = [0] * 6
        self.buttons = 0

    def poll(self):
        if self.dev is None:
            if time.monotonic() >= self._next_try:
                self.try_open()
            return
        for _ in range(64):
            try:
                data = self.dev.read(64)
            except (OSError, IOError):
                self._lost()
                return
            if not data:
                return
            rid = data[0]
            if rid == 1 and len(data) >= 7:
                self.raw[0:3] = [_s16(data[1], data[2]), _s16(data[3], data[4]), _s16(data[5], data[6])]
                if len(data) >= 13:  # some models send rotation in the same report
                    self.raw[3:6] = [_s16(data[7], data[8]), _s16(data[9], data[10]), _s16(data[11], data[12])]
            elif rid == 2 and len(data) >= 7:
                self.raw[3:6] = [_s16(data[1], data[2]), _s16(data[3], data[4]), _s16(data[5], data[6])]
            elif rid == 3 and len(data) >= 2:
                self.buttons = data[1]

    def raw_axis(self, i):
        """Not clamped, so calibration can find ends beyond max_raw."""
        sn = self.cfg["spacenav"]
        r = self.raw[i] if i < 6 else 0
        if abs(r) < sn["deadzone"]:
            return 0.0
        return r / sn["max_raw"]

    def axis(self, i):
        return max(-1.0, min(1.0, self.raw_axis(i)))

    def button(self, i):
        return bool(self.buttons & (1 << i))

    def hat(self, i):
        return (0, 0)

    def axis_label(self, i):
        return SPACENAV_AXES[i] if i < 6 else f"Axis {i + 1}"


class Inputs:
    def __init__(self, cfg):
        self.cfg = cfg
        self.spacenav = SpaceNavDevice(cfg)
        self.devices = {}
        self.refresh()

    def set_config(self, cfg):
        self.cfg = cfg
        self.spacenav.cfg = cfg

    def calibration(self, dev_id, i):
        return self.cfg.get("calibration", {}).get(dev_id, {}).get(str(i))

    def axis(self, dev, i):
        """Calibrated axis value of a device, -1..1."""
        cal = self.calibration(dev.id, i)
        return apply_calibration(dev.raw_axis(i), cal) if cal else dev.axis(i)

    def refresh(self):
        devs, counts = {}, {}
        for i in range(pygame.joystick.get_count()):
            j = pygame.joystick.Joystick(i)
            name = j.get_name()
            if any(p in name.lower() for p in HIDDEN_NAME_PARTS):
                continue
            counts[name] = counts.get(name, 0) + 1
            dev_id = name if counts[name] == 1 else f"{name} #{counts[name]}"
            devs[dev_id] = JoyDevice(dev_id, j)
        devs[SPACENAV_ID] = self.spacenav
        self.devices = devs

    def ordered(self):
        joys = sorted((d for k, d in self.devices.items() if k != SPACENAV_ID), key=lambda d: d.id.lower())
        return joys + [self.spacenav]

    def handle_event(self, e):
        if e.type in (pygame.JOYDEVICEADDED, pygame.JOYDEVICEREMOVED):
            self.refresh()
            return True
        return False

    def poll(self):
        self.spacenav.poll()

    def curve_input(self, src):
        """An axis input's value as it goes into its curve (calibrated, deadzone and invert applied), or None."""
        dev = self.devices.get(src["dev"])
        if dev is None or not dev.connected:
            return None
        v = self.axis(dev, src["index"])
        dz = src.get("deadzone", 0.0)
        if dz:
            v = 0.0 if abs(v) < dz else math.copysign((abs(v) - dz) / (1 - dz), v)
        return -v if src.get("invert") else v

    def read(self, src):
        dev = self.devices.get(src["dev"])
        kind = src["kind"]
        if dev is None or not dev.connected:
            return (0, 0) if kind == "hat" else (0.0 if kind == "axis" else False)
        if kind == "axis":
            return apply_ranges(apply_curve(self.curve_input(src), src.get("curve")), src)
        if kind == "button":
            return dev.button(src["index"])
        if kind == "hatdir":
            x, y = dev.hat(src["index"])
            dx, dy = HAT_DIRS[src["dir"]]
            return (dx != 0 and x == dx) or (dy != 0 and y == dy)
        if kind == "hat":
            return dev.hat(src["index"])
        return False

    def missing_devices(self, cfg):
        needed = set()
        for _, _, out in all_outputs(cfg):
            for section in ("axes", "buttons", "povs"):
                for srcs in out[section].values():
                    needed.update(s["dev"] for s in srcs)
        return sorted(d for d in needed if d not in self.devices or not self.devices[d].connected)


# ---------------------------------------------------------------- output
def hat_to_pov(x, y):
    """Hat (x, y in -1/0/1, y = 1 is up) -> continuous POV value as vJoy wants it: hundredths of a degree,
    0 = up, clockwise (9000 = right), -1 = centered."""
    if x == 0 and y == 0:
        return -1
    return int(round(math.degrees(math.atan2(x, y)) % 360 * 100)) % 36000


def compute_outputs(cfg, inputs):
    """Combine all mapped inputs. Axes are summed (then clamped), buttons OR-ed, POV hats are built from
    their four directions (two neighbours pressed = a diagonal)."""
    result = {}
    for vid, out in cfg["vjoy"].items():
        axes = {}
        for name, srcs in out["axes"].items():
            if srcs:
                axes[name] = max(-1.0, min(1.0, sum(inputs.read(s) for s in srcs)))
        buttons = {int(n): any(inputs.read(s) for s in srcs) for n, srcs in out["buttons"].items() if srcs}
        dirs = {}  # POV number -> [x, y] from its four direction "buttons"
        for key, srcs in out["povs"].items():
            n, _, d = key.partition("-")
            if not srcs or d not in HAT_DIRS:
                continue
            xy = dirs.setdefault(int(n), [0, 0])
            if any(inputs.read(s) for s in srcs):
                xy[0] += HAT_DIRS[d][0]
                xy[1] += HAT_DIRS[d][1]
        povs = {n: hat_to_pov(max(-1, min(1, x)), max(-1, min(1, y))) for n, (x, y) in dirs.items()}
        result[int(vid)] = {"axes": axes, "buttons": buttons, "povs": povs, "disabled": bool(out.get("disabled"))}
    return result


class VJoyOutput:
    def __init__(self):
        self.enabled = True
        self.disabled = set()  # outputs switched off one by one ("disabled" in the config)
        self.devs = {}
        self.errors = {}
        self.retry_at = {}
        self.last = {}
        self._info = {}
        self._info_at = 0.0
        self.global_error = None
        try:
            import pyvjoy
            import pyvjoy._sdk as sdk
            self.pyvjoy = pyvjoy
            self.vj = sdk._vj
            if not self.vj.vJoyEnabled():
                self.global_error = "vJoy driver is not enabled"
        except Exception as e:  # DLL missing, wrong version, ...
            self.pyvjoy = None
            self.vj = None
            self.global_error = f"vJoy not available: {e}"

    # ---- device info (cached)
    def _refresh_info(self):
        now = time.monotonic()
        if now - self._info_at < 2.0:
            return
        self._info_at = now
        self._info = {}
        if self.vj is None:
            return
        for vid in range(1, MAX_VJOY_ID + 1):
            try:
                st = self.vj.GetVJDStatus(vid)
                if st == VJD_STAT_MISS:
                    continue
                self._info[vid] = {
                    "status": st,
                    "buttons": self.vj.GetVJDButtonNumber(vid),
                    "axes": [a for a in VJOY_AXES if self.vj.GetVJDAxisExist(vid, VJOY_USAGES[a])],
                    "povs": self.vj.GetVJDContPovNumber(vid),
                }
            except Exception:
                continue

    def available_ids(self):
        self._refresh_info()
        return sorted(self._info)

    def info(self, vid):
        self._refresh_info()
        return self._info.get(vid)

    def status(self, vid):
        if self.global_error:
            return "error", self.global_error
        if vid in self.devs:
            return "ok", "sending"
        if vid in self.disabled:
            return "off", "this output is disabled"
        if not self.enabled:
            return "off", "output switched off"
        if vid in self.errors:
            return "error", self.errors[vid]
        return "off", "nothing mapped yet"

    # ---- open / close
    def _open(self, vid, now):
        if vid in self.devs:
            return self.devs[vid]
        if self.pyvjoy is None or now < self.retry_at.get(vid, 0.0):
            return None
        self.retry_at[vid] = now + 3.0
        st = self.vj.GetVJDStatus(vid)
        if st == VJD_STAT_MISS:
            self.errors[vid] = "not enabled in Configure vJoy"
            return None
        if st == VJD_STAT_BUSY:
            self.errors[vid] = "in use by another program (Joystick Gremlin? mapper running twice?)"
            return None
        try:
            dev = self.pyvjoy.VJoyDevice(vid)
        except Exception as e:
            self.errors[vid] = f"could not open: {e}"
            return None
        self.devs[vid] = dev
        self.last[vid] = {}
        self.errors.pop(vid, None)
        self._info_at = 0.0
        self._reset_all(vid, dev)
        return dev

    def _reset_all(self, vid, dev):
        info = self.info(vid) or {"axes": VJOY_AXES, "buttons": 0, "povs": 0}
        try:
            for a in info["axes"]:
                dev.set_axis(VJOY_USAGES[a], 0x4000)
            for b in range(1, info["buttons"] + 1):
                dev.set_button(b, 0)
            for p in range(1, info["povs"] + 1):
                dev.set_cont_pov(p, -1)
        except Exception:
            pass

    def _release(self, vid):
        dev = self.devs.pop(vid, None)
        self.last.pop(vid, None)
        if dev is None:
            return
        self._reset_all(vid, dev)
        try:
            self.vj.RelinquishVJD(vid)
        except Exception:
            pass
        self._info_at = 0.0

    def set_enabled(self, on):
        self.enabled = on
        if not on:
            for vid in list(self.devs):
                self._release(vid)
        self.retry_at.clear()
        self.errors.clear()

    def close(self):
        for vid in list(self.devs):
            self._release(vid)

    # ---- write
    def write(self, outputs):
        self.disabled = {v for v, o in outputs.items() if o.get("disabled")}
        if not self.enabled or self.pyvjoy is None:
            return
        now = time.monotonic()
        for vid in [v for v in self.devs if v not in outputs or not self._has_any(outputs[v])]:
            self._release(vid)
        for vid, out in outputs.items():
            if not self._has_any(out):
                continue
            dev = self._open(vid, now)
            if dev is None:
                continue
            info = self.info(vid) or {"axes": VJOY_AXES, "buttons": 128, "povs": 4}
            last = self.last[vid]
            current = set()
            try:
                for name, v in out["axes"].items():
                    if name not in info["axes"]:
                        continue
                    key = ("a", name)
                    current.add(key)
                    val = int(0x4000 + v * 0x3FFF)  # -1..1 -> vJoy's 1..32767 (0x4000 = center)
                    if last.get(key) != val:
                        dev.set_axis(VJOY_USAGES[name], val)
                        last[key] = val
                for n, on in out["buttons"].items():
                    if not 1 <= n <= info["buttons"]:
                        continue
                    key = ("b", n)
                    current.add(key)
                    if last.get(key) != on:
                        dev.set_button(n, 1 if on else 0)
                        last[key] = on
                for n, val in out["povs"].items():
                    if not 1 <= n <= info["povs"]:
                        continue
                    key = ("p", n)
                    current.add(key)
                    if last.get(key) != val:
                        dev.set_cont_pov(n, val)
                        last[key] = val
                for key in [k for k in last if k not in current]:  # mapping was removed: reset it
                    kind, n = key
                    if kind == "a":
                        dev.set_axis(VJOY_USAGES[n], 0x4000)
                    elif kind == "b":
                        dev.set_button(n, 0)
                    else:
                        dev.set_cont_pov(n, -1)
                    del last[key]
            except Exception as e:
                self.errors[vid] = f"write failed: {e}"
                self._release(vid)

    @staticmethod
    def _has_any(out):
        return not out.get("disabled") and bool(out["axes"] or out["buttons"] or out["povs"])


# ---------------------------------------------------------------- Xbox 360 (XInput) output
def compute_xbox(cfg, inputs):
    """Per virtual pad: sticks -1..1 (summed), triggers 0..1, buttons (D-pad included) OR-ed."""
    result = {}
    for pid, out in cfg.get("xbox", {}).items():
        axes = {}
        for name, srcs in out["axes"].items():
            if not srcs:
                continue
            if name in XBOX_TRIGGERS:
                # -1..1 -> 0..1 (the input range is already applied in read)
                axes[name] = max(0.0, min(1.0, sum((inputs.read(s) + 1.0) / 2.0 for s in srcs)))
            else:
                axes[name] = max(-1.0, min(1.0, sum(inputs.read(s) for s in srcs)))
        buttons = {n: any(inputs.read(s) for s in srcs) for n, srcs in out["buttons"].items() if srcs}
        mapped = any(srcs for section in ("axes", "buttons", "povs") for srcs in out[section].values())
        result[int(pid)] = {"axes": axes, "buttons": buttons, "mapped": mapped, "disabled": bool(out.get("disabled"))}
    return result


class XboxOutput:
    """Virtual Xbox 360 controllers. A pad is plugged in while it has mappings and output is on."""

    def __init__(self):
        self.enabled = True
        self.disabled = set()
        self.pads = {}
        self.last = {}
        self.errors = {}
        self.retry_at = {}
        self.global_error = None
        try:
            import vgamepad
            self.vg = vgamepad
        except Exception as e:  # package missing or ViGEmBus driver not installed
            self.vg = None
            self.global_error = f"Xbox output unavailable: {e}"

    def status(self, pid):
        if self.global_error:
            return "error", self.global_error
        if pid in self.pads:
            return "ok", "virtual Xbox controller plugged in"
        if pid in self.disabled:
            return "off", "this output is disabled"
        if not self.enabled:
            return "off", "output switched off"
        if pid in self.errors:
            return "error", self.errors[pid]
        return "off", "nothing mapped yet"

    def _open(self, pid, now):
        if pid in self.pads:
            return self.pads[pid]
        if self.vg is None or now < self.retry_at.get(pid, 0.0):
            return None
        self.retry_at[pid] = now + 3.0
        try:
            pad = self.vg.VX360Gamepad()
        except Exception as e:
            self.errors[pid] = f"could not create virtual pad (is ViGEmBus installed?): {e}"
            return None
        self.pads[pid] = pad
        self.last[pid] = None
        self.errors.pop(pid, None)
        return pad

    def _release(self, pid):
        pad = self.pads.pop(pid, None)
        self.last.pop(pid, None)
        if pad is None:
            return
        try:
            pad.reset()
            pad.update()
        except Exception:
            pass
        del pad  # unplugs the virtual controller

    def set_enabled(self, on):
        self.enabled = on
        if not on:
            for pid in list(self.pads):
                self._release(pid)
        self.retry_at.clear()
        self.errors.clear()

    def close(self):
        for pid in list(self.pads):
            self._release(pid)

    def write(self, outputs):
        self.disabled = {p for p, o in outputs.items() if o.get("disabled")}
        if not self.enabled or self.vg is None:
            return
        now = time.monotonic()
        for pid in [p for p in self.pads if p not in outputs or not self._has_any(outputs[p])]:
            self._release(pid)
        for pid, out in outputs.items():
            if not self._has_any(out):
                continue
            pad = self._open(pid, now)
            if pad is None:
                continue
            a, b = out["axes"], out["buttons"]
            state = (round(a.get("lx", 0.0), 4), round(a.get("ly", 0.0), 4),
                     round(a.get("rx", 0.0), 4), round(a.get("ry", 0.0), 4),
                     max(a.get("lt", 0.0), 1.0 if b.get("LT") else 0.0),
                     max(a.get("rt", 0.0), 1.0 if b.get("RT") else 0.0),
                     tuple(sorted(n for n, on in b.items() if on and n in XBOX_XUSB)))
            if state == self.last[pid]:
                continue
            try:
                pad.left_joystick_float(x_value_float=state[0], y_value_float=state[1])
                pad.right_joystick_float(x_value_float=state[2], y_value_float=state[3])
                pad.left_trigger_float(value_float=state[4])
                pad.right_trigger_float(value_float=state[5])
                for name, xusb in XBOX_XUSB.items():
                    btn = getattr(self.vg.XUSB_BUTTON, "XUSB_GAMEPAD_" + xusb)
                    if name in state[6]:
                        pad.press_button(button=btn)
                    else:
                        pad.release_button(button=btn)
                pad.update()
                self.last[pid] = state
            except Exception as e:
                self.errors[pid] = f"write failed: {e}"
                self._release(pid)

    @staticmethod
    def _has_any(out):
        return not out.get("disabled") and out.get("mapped", False)
