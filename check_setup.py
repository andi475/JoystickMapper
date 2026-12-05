"""Checks everything Joystick Mapper needs and prints what is missing.
Run:  python check_setup.py   (install.bat runs it automatically)"""
import os
import subprocess
import sys

os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

OK, WARN, BAD = "[ OK ]", "[NOTE]", "[FAIL]"
problems = 0


def line(tag, text):
    global problems
    if tag == BAD:
        problems += 1
    print(f"  {tag} {text}")


def service_running(name):
    try:
        out = subprocess.run(["sc", "query", name], capture_output=True, text=True, timeout=10).stdout
    except Exception:
        return None
    if "RUNNING" in out:
        return True
    return False if "STATE" in out else None


print("Joystick Mapper - setup check\n")
print(f"Python: {sys.executable} ({sys.version.split()[0]})")

# --- Python packages
for mod, pkg in (("hid", "hidapi"), ("pyvjoy", "pyvjoy"), ("pygame", "pygame-ce")):
    try:
        __import__(mod)
        line(OK, f"Python package {pkg}")
    except Exception as e:
        line(BAD, f"Python package {pkg} missing or broken ({e}) - run install.bat")
for mod, pkg in (("pystray", "pystray"), ("PIL", "Pillow")):
    try:
        __import__(mod)
        line(OK, f"Python package {pkg} (tray icon for Play)")
    except Exception as e:
        line(WARN, f"Python package {pkg} missing ({e}) - Play runs without a tray icon; run install.bat")

# --- vJoy driver and devices
try:
    import pyvjoy._sdk as sdk
    vj = sdk._vj
    if vj.vJoyEnabled():
        ids = [i for i in range(1, 17) if vj.GetVJDStatus(i) != 3]
        if ids:
            busy = [i for i in ids if vj.GetVJDStatus(i) == 2]
            line(OK, f"vJoy driver, devices: {', '.join(map(str, ids))}"
                     + (f" (in use by another program: {', '.join(map(str, busy))})" if busy else ""))
        else:
            line(BAD, "vJoy is installed but no device is enabled - open 'Configure vJoy' and enable device 1")
    else:
        line(BAD, "vJoy driver is installed but not enabled - open 'Configure vJoy' and tick 'Enable vJoy'")
except Exception as e:
    line(BAD, f"vJoy not found ({e}) - install vJoy: https://github.com/BrunnerInnovation/vJoy/releases")

# --- optional: Xbox output
vigem = service_running("ViGEmBus")
try:
    import vgamepad  # noqa: F401
    line(OK if vigem else WARN, "Xbox output: vgamepad installed" +
         ("" if vigem else ", but the ViGEmBus driver is not running"))
except Exception:
    line(WARN, "Xbox output not installed (optional) - run install.bat and answer 'y' to Xbox support")

# --- optional: HidHide
hidhide = service_running("HidHide")
if hidhide:
    line(WARN, "HidHide is running. If a joystick is missing in the mapper, add this file to HidHide's "
               f"'Applications' list:\n         {sys.executable}")
else:
    line(OK, "HidHide not running (optional - use it to hide your real devices from games)")

# --- devices the mapper can see
try:
    import pygame
    pygame.init()
    pygame.joystick.init()
    names = [pygame.joystick.Joystick(i).get_name() for i in range(pygame.joystick.get_count())]
    real = [n for n in names if "vjoy" not in n.lower()]
    line(OK if real else WARN, "Game controllers visible: " + (", ".join(real) if real else "none"))
except Exception as e:
    line(BAD, f"Could not list game controllers ({e})")

try:
    import hid
    sn = [d for d in hid.enumerate() if d["vendor_id"] in (0x046D, 0x256F)
          and "space" in (d.get("product_string") or "").lower()]
    if sn:
        line(OK, f"3Dconnexion device: {sn[0].get('product_string')}")
except Exception:
    pass

print()
print("Everything needed is in place." if problems == 0 else f"{problems} problem(s) found - see [FAIL] above.")
sys.exit(1 if problems else 0)
