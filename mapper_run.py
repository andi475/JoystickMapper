"""Joystick Mapper without the editor - use this while playing.
Reads mapper_config.json (made with mapper_ui.py), feeds vJoy and the Xbox pads, and reloads the
config automatically when you save it in the editor. Shows a tray icon (status, pause, open editor,
quit). Stop with the tray icon's Quit, or Ctrl+C in the console."""
import argparse
import os
import queue
import subprocess
import sys
import time
import traceback

import mapper_core as core  # sets SDL env vars before pygame is imported
import pygame
from mapper_core import CONFIG_PATH, Inputs, VJoyOutput, XboxOutput, compute_outputs, compute_xbox, load_config

HERE = os.path.dirname(os.path.abspath(__file__))
TITLE = "Joystick Mapper - Play"


def message_box(text, error=True):
    print(text, file=sys.stderr if error else sys.stdout)
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, text, TITLE, 0x10 if error else 0x40)
    except Exception:
        pass


def already_running():
    """A named mutex: a second Play would only fight the first one over vJoy."""
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        already_running.handle = k32.CreateMutexW(None, False, "JoystickMapper.Play")  # kept open until exit
        return k32.GetLastError() == 183  # ERROR_ALREADY_EXISTS
    except Exception:
        return False


# ---------------------------------------------------------------- start with Windows
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "JoystickMapper.Play"


def autostart_command():
    # python.exe in a hidden console, like the Start Menu shortcut (HidHide allows python.exe, not pythonw.exe)
    conhost = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "conhost.exe")
    return f'"{conhost}" --headless "{sys.executable}" "{os.path.join(HERE, "mapper_run.py")}"'


def autostart_get():
    """The registered command, or None."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return winreg.QueryValueEx(k, RUN_NAME)[0]
    except OSError:
        return None


def autostart_set(on):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, autostart_command())
        else:
            try:
                winreg.DeleteValue(k, RUN_NAME)
            except FileNotFoundError:
                pass


def autostart_refresh():
    """If autostart is on but points to an old folder or Python, point it here."""
    cur = autostart_get()
    if cur and cur != autostart_command():
        try:
            autostart_set(True)
        except OSError:
            pass


def summary(cfg, inputs, out):
    print("Devices:", ", ".join(d.id for d in inputs.ordered() if d.connected) or "none")
    for d in inputs.missing_devices(cfg):
        print(f"  ! '{d}' is used in the config but not connected - its inputs read as neutral")
    for vid, o in sorted(cfg["vjoy"].items(), key=lambda kv: int(kv[0])):
        n_axes = sum(1 for s in o["axes"].values() if s)
        n_btn = sum(1 for s in o["buttons"].values() if s)
        n_pov = len({k.partition("-")[0] for k, s in o["povs"].items() if s})
        off = "  (disabled - not sent)" if o.get("disabled") else ""
        print(f"  vJoy {vid}: {n_axes} axes, {n_btn} buttons, {n_pov} POV hats mapped{off}")
    for pid, o in sorted(cfg.get("xbox", {}).items(), key=lambda kv: int(kv[0])):
        n_axes = sum(1 for s in o["axes"].values() if s)
        n_btn = sum(1 for s in o["buttons"].values() if s)
        off = "  (disabled - not sent)" if o.get("disabled") else ""
        print(f"  Xbox {pid}: {n_axes} sticks/triggers, {n_btn} buttons, "
              f"D-pad {'yes' if any(o['buttons'].get(b) for b in ('UP', 'RIGHT', 'DOWN', 'LEFT')) else 'no'}{off}")


# ---------------------------------------------------------------- tray icon
def _load_icon_image():
    from PIL import Image
    ico = os.path.join(HERE, "icon.ico")
    try:
        img = Image.open(ico)
        img.load()
        return img.convert("RGBA")
    except Exception:
        pass
    try:  # no icon.ico yet (install.bat makes it): render the SVG with pygame
        surf = pygame.image.load_sized_svg(os.path.join(HERE, "Icon.svg"), (64, 64))
        return Image.frombytes("RGBA", surf.get_size(), pygame.image.tobytes(surf, "RGBA"))
    except Exception:
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        from PIL import ImageDraw
        ImageDraw.Draw(img).ellipse((8, 8, 56, 56), fill=(90, 160, 255, 255))
        return img


class Tray:
    """Tray icon running in its own thread. Menu clicks are queued; the main loop handles them."""

    def __init__(self):
        import pystray
        from PIL import ImageOps
        self.pystray = pystray
        self.actions = queue.SimpleQueue()
        self.lines = ["Starting..."]
        self.paused = False
        self.editor_open = False
        self.img = _load_icon_image()
        gray = ImageOps.grayscale(self.img).convert("RGBA")
        gray.putalpha(self.img.getchannel("A").point(lambda a: a // 2))
        self.img_off = gray
        item = pystray.MenuItem
        self.icon = pystray.Icon("JoystickMapperPlay", self.img, TITLE, menu=pystray.Menu(lambda: (
            item(TITLE, None, enabled=False),
            *[item("    " + line, None, enabled=False) for line in self.lines],
            pystray.Menu.SEPARATOR,
            item("Open editor (pauses Play)", self._post("editor"), default=True, enabled=not self.editor_open),
            item("Pause output", self._post("pause"), checked=lambda i: self.paused, enabled=not self.editor_open),
            item("Reload config", self._post("reload")),
            pystray.Menu.SEPARATOR,
            item("Start with Windows", self._toggle_autostart, checked=lambda i: autostart_get() is not None),
            pystray.Menu.SEPARATOR,
            item("Quit", self._post("quit")),
        )))
        self.icon.run_detached()

    def _toggle_autostart(self, icon, item):
        on = autostart_get() is None
        try:
            autostart_set(on)
            print("Start with Windows:", "on" if on else "off")
        except OSError as e:
            self.notify(f"Could not change autostart: {e}")
        self.icon.update_menu()

    def _post(self, name):
        return lambda icon, item: self.actions.put(name)

    def set_state(self, lines, active):
        self.lines = lines
        self.icon.icon = self.img if active else self.img_off
        state = "paused" if self.paused else ("editor open - paused" if self.editor_open else
                                              ("running" if active else "nothing sent"))
        self.icon.title = f"{TITLE}: {state}"[:127]
        self.icon.update_menu()

    def notify(self, text):
        try:
            self.icon.notify(text, TITLE)
        except Exception:
            pass

    def stop(self):
        try:
            self.icon.stop()
        except Exception:
            pass


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", default=CONFIG_PATH)
    ap.add_argument("--no-tray", action="store_true", help="console only, no tray icon")
    args = ap.parse_args()
    if already_running():
        message_box("Joystick Mapper - Play is already running (see the tray icon).", error=False)
        return
    autostart_refresh()
    if not os.path.exists(args.config):
        message_box(f"{args.config} not found.\n\nCreate your mapping in the Joystick Mapper editor and click Save first.")
        return

    pygame.init()
    pygame.joystick.init()
    cfg = load_config(args.config)
    mtime = os.path.getmtime(args.config)
    inputs = Inputs(cfg)
    out = VJoyOutput()
    xout = XboxOutput()
    if out.global_error and cfg["vjoy"]:
        message_box(out.global_error)
        return
    if xout.global_error and cfg.get("xbox"):
        print(xout.global_error)

    tray = None
    if not args.no_tray:
        try:
            tray = Tray()
        except Exception as e:  # pystray/Pillow missing: console only
            print(f"No tray icon ({e}). Run install.bat to add it.")
    summary(cfg, inputs, out)
    print("Running. " + ("Quit from the tray icon or press Ctrl+C." if tray else "Press Ctrl+C to stop."))

    def set_output(on):
        out.set_enabled(on)
        xout.set_enabled(on)

    def reload():
        nonlocal cfg, mtime
        mtime = os.path.getmtime(args.config)
        cfg = load_config(args.config)
        inputs.set_config(cfg)
        print("Config reloaded.")
        summary(cfg, inputs, out)

    clock = pygame.time.Clock()
    shown = {}
    next_check = 0.0
    editor = None
    try:
        while True:
            before = set(inputs.devices)
            for e in pygame.event.get():
                inputs.handle_event(e)
            if set(inputs.devices) != before:  # SDL also sends "added" events for devices present at start
                print("Devices changed.")
                summary(cfg, inputs, out)
            inputs.poll()
            out.write(compute_outputs(cfg, inputs))
            xout.write(compute_xbox(cfg, inputs))

            # tray menu clicks
            quit_now = False
            while tray and not tray.actions.empty():
                act = tray.actions.get()
                if act == "quit":
                    quit_now = True
                elif act == "pause" and not tray.editor_open:
                    tray.paused = not tray.paused
                    set_output(not tray.paused)
                    print("Output paused." if tray.paused else "Output resumed.")
                    next_check = 0.0
                elif act == "reload":
                    try:
                        reload()
                    except (OSError, ValueError) as e:
                        tray.notify(f"Could not reload the config: {e}")
                elif act == "editor" and editor is None:
                    set_output(False)  # the editor sends to vJoy itself while it is open
                    try:
                        editor = subprocess.Popen([sys.executable, os.path.join(HERE, "mapper_ui.py")], cwd=HERE,
                                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                        tray.editor_open = True
                        print("Editor opened - Play is paused until it is closed.")
                    except OSError as e:
                        set_output(not tray.paused)
                        tray.notify(f"Could not start the editor: {e}")
                    next_check = 0.0
            if quit_now:
                break
            if editor is not None and editor.poll() is not None:  # editor closed: pick up its changes
                editor = None
                tray.editor_open = False
                try:
                    reload()
                except (OSError, ValueError) as e:
                    print("Could not reload config:", e)
                set_output(not tray.paused)
                print("Editor closed - Play is running again.")
                next_check = 0.0

            now = time.monotonic()
            if now >= next_check:
                next_check = now + 1.0
                targets = [("vJoy", int(v), out) for v in cfg["vjoy"]] + \
                          [("Xbox", int(p), xout) for p in cfg.get("xbox", {})]
                lines, active = [], False
                for label, tid, o in targets:
                    st = o.status(tid)
                    active = active or st[0] == "ok"
                    lines.append(f"{label} {tid}: {st[1]}")
                    if shown.get((label, tid)) != st:
                        if tray and st[0] == "error" and not tray.editor_open:
                            tray.notify(f"{label} {tid}: {st[1]}")
                        shown[(label, tid)] = st
                        print(f"{label} {tid}: {st[1]}")
                missing = inputs.missing_devices(cfg)
                if missing:
                    lines.append("Not connected: " + ", ".join(missing))
                if tray:
                    tray.set_state(lines or ["Nothing mapped"], active)
                try:
                    if os.path.getmtime(args.config) != mtime:
                        reload()
                except (OSError, ValueError) as e:
                    print("Could not reload config:", e)
            clock.tick(500)
    except KeyboardInterrupt:
        pass
    finally:
        out.close()
        xout.close()
        if tray:
            tray.stop()
        print("Stopped - vJoy and Xbox pads released.")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except BaseException as e:
        if isinstance(e, KeyboardInterrupt):
            raise
        message_box(f"Joystick Mapper - Play stopped because of an error:\n\n{type(e).__name__}: {e}\n\n"
                    + traceback.format_exc()[-1500:])
