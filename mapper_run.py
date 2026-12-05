"""Joystick Mapper without a window - use this while playing.
Reads mapper_config.json (made with mapper_ui.py), feeds vJoy, and reloads the
config automatically when you save it in the editor. Stop with Ctrl+C."""
import argparse
import os
import time

import mapper_core as core  # sets SDL env vars before pygame is imported
import pygame
from mapper_core import CONFIG_PATH, Inputs, VJoyOutput, XboxOutput, compute_outputs, compute_xbox, load_config


def summary(cfg, inputs, out):
    print("Devices:", ", ".join(d.id for d in inputs.ordered() if d.connected) or "none")
    for d in inputs.missing_devices(cfg):
        print(f"  ! '{d}' is used in the config but not connected - its inputs read as neutral")
    for vid, o in sorted(cfg["vjoy"].items(), key=lambda kv: int(kv[0])):
        n_axes = sum(1 for s in o["axes"].values() if s)
        n_btn = sum(1 for s in o["buttons"].values() if s)
        n_pov = sum(1 for s in o["povs"].values() if s)
        off = "  (disabled - not sent)" if o.get("disabled") else ""
        print(f"  vJoy {vid}: {n_axes} axes, {n_btn} buttons, {n_pov} POV hats mapped{off}")
    for pid, o in sorted(cfg.get("xbox", {}).items(), key=lambda kv: int(kv[0])):
        n_axes = sum(1 for s in o["axes"].values() if s)
        n_btn = sum(1 for s in o["buttons"].values() if s)
        off = "  (disabled - not sent)" if o.get("disabled") else ""
        print(f"  Xbox {pid}: {n_axes} sticks/triggers, {n_btn} buttons, "
              f"D-pad {'yes' if o['povs'].get('dpad') else 'no'}{off}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", default=CONFIG_PATH)
    args = ap.parse_args()
    if not os.path.exists(args.config):
        raise SystemExit(f"{args.config} not found - create it with mapper_ui.py first.")

    pygame.init()
    pygame.joystick.init()
    cfg = load_config(args.config)
    mtime = os.path.getmtime(args.config)
    inputs = Inputs(cfg)
    out = VJoyOutput()
    xout = XboxOutput()
    if out.global_error and cfg["vjoy"]:
        raise SystemExit(out.global_error)
    if xout.global_error and cfg.get("xbox"):
        print(xout.global_error)
    summary(cfg, inputs, out)
    print("Running. Press Ctrl+C to stop.")

    clock = pygame.time.Clock()
    shown = {}
    next_check = 0.0
    try:
        while True:
            for e in pygame.event.get():
                if inputs.handle_event(e):
                    print("Devices changed.")
                    summary(cfg, inputs, out)
            inputs.poll()
            out.write(compute_outputs(cfg, inputs))
            xout.write(compute_xbox(cfg, inputs))

            now = time.monotonic()
            if now >= next_check:
                next_check = now + 1.0
                targets = [("vJoy", int(v), out) for v in cfg["vjoy"]] + \
                          [("Xbox", int(p), xout) for p in cfg.get("xbox", {})]
                for label, tid, o in targets:
                    st = o.status(tid)
                    if shown.get((label, tid)) != st:
                        shown[(label, tid)] = st
                        print(f"{label} {tid}: {st[1]}")
                try:
                    m = os.path.getmtime(args.config)
                    if m != mtime:
                        mtime = m
                        cfg = load_config(args.config)
                        inputs.set_config(cfg)
                        print("Config reloaded.")
                        summary(cfg, inputs, out)
                except (OSError, ValueError) as e:
                    print("Could not reload config:", e)
            clock.tick(500)
    except KeyboardInterrupt:
        pass
    finally:
        out.close()
        xout.close()
        print("Stopped - vJoy and Xbox pads released.")


if __name__ == "__main__":
    main()
