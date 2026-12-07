# 3. mapper_core.py – the engine

`mapper_core.py` does all the work that is not drawing: it reads devices, does the math, and writes to the virtual devices. It has no window and no user interface, so it is the easiest file to read first and the safest to experiment with.

It is organised in sections marked by `# ----` comment lines, in this order:

| Section | Main names | Page section |
|---|---|---|
| constants | `VJOY_AXES`, `XBOX_*`, `PRESET_CURVES`, `DEADZONES`, `HAT_DIRS` … | [Constants](#constants) |
| config | `default_config`, `load_config`, `save_config`, `hats_as_buttons`, `vjoy_out`, `xbox_out`, `all_outputs`, `input_key` | [Config helpers](#config-helpers) |
| curves | `apply_curve`, `apply_ranges`, `curve_label`, `curve_points` | [The math](#the-math) |
| calibration | `apply_calibration` | [The math](#the-math) |
| input devices | `JoyDevice`, `SpaceNavDevice`, `Inputs` | [Reading devices](#reading-devices) |
| output | `compute_outputs`, `hat_to_pov`, `VJoyOutput` | [Writing to vJoy](#writing-to-vjoy) |
| Xbox | `compute_xbox`, `XboxOutput` | [Writing to Xbox pads](#writing-to-xbox-pads) |

## The classes

```mermaid
classDiagram
    class Inputs {
        cfg
        spacenav : SpaceNavDevice
        devices : dict id to device
        refresh()
        ordered()
        handle_event(e)
        poll()
        calibration(dev_id, i)
        axis(dev, i)
        curve_input(src)
        read(src)
        missing_devices(cfg)
    }
    class JoyDevice {
        id
        name
        joy : pygame Joystick
        connected
        num_axes, num_buttons, num_hats
        axis(i)
        raw_axis(i)
        button(i)
        hat(i)
        axis_label(i)
    }
    class SpaceNavDevice {
        id = "SpaceNavigator"
        dev : hid device
        raw : 6 ints
        buttons : bit mask
        connected, error
        try_open()
        poll()
        raw_axis(i)
        axis(i)
        button(i)
        hat(i)
        axis_label(i)
    }
    class VJoyOutput {
        enabled
        disabled : set of ids
        devs : open devices
        last : last values sent
        errors, retry_at
        global_error
        available_ids()
        info(vid)
        status(vid)
        set_enabled(on)
        write(outputs)
        close()
    }
    class XboxOutput {
        enabled
        disabled
        pads : open virtual pads
        last
        errors, retry_at
        global_error
        status(pid)
        set_enabled(on)
        write(outputs)
        close()
    }
    Inputs "1" o-- "*" JoyDevice
    Inputs "1" *-- "1" SpaceNavDevice
```

`JoyDevice` and `SpaceNavDevice` have **the same methods** (`axis`, `raw_axis`, `button`, `hat`, `axis_label`, and the attributes `id`, `name`, `connected`, `num_axes` …). The rest of the code never checks which one it has. If you wanted to support another special device, you would write a third class with those methods and add it in `Inputs.refresh`.

## Constants

The top of the file defines the vocabulary used everywhere:

- **`VJOY_AXES`** `["x", "y", "z", "rx", "ry", "rz", "sl0", "sl1"]` and `VJOY_USAGES` (their HID usage numbers `0x30`…`0x37`, which pyvjoy wants).
- **`XBOX_AXES`**, `XBOX_TRIGGERS`, `XBOX_BUTTONS`, and `XBOX_XUSB`, which maps our button names to vgamepad's names.
- **`HAT_DIRS`** maps a direction to the `(x, y)` a hat reports: `up = (0, 1)` … The order matters: the editor shows the directions in this order.
- **`PRESET_CURVES`**: `(name, exponent)` pairs. The editor makes one button per entry, in this order.
- **`DEADZONES`**: the values the **DZ** button cycles through.
- **`HIDDEN_NAME_PARTS`**: devices with these words in their name are not listed as inputs. They are vJoy itself, our own virtual Xbox pads, and the SpaceNavigator's broken DirectInput view.

## Config helpers

| Function | Does |
|---|---|
| `default_config()` | A new, empty config dict |
| `load_config(path)` | Reads the JSON, fills in missing keys, upgrades old formats (see [old files](02-config-format.md#old-files)) |
| `save_config(cfg, path)` | Writes atomically: to a `.tmp` file, then `os.replace` |
| `vjoy_out(cfg, vid)` / `xbox_out(cfg, pid)` | The output dict for that id, **created if missing**. Note: just looking at an output with these adds it to the config. |
| `all_outputs(cfg)` | Yields `(kind, id, out)` for every vJoy and Xbox output, handy for loops |
| `input_key(src)` | `(dev, kind, index, dir)`: compare inputs with this, never compare dicts |
| `pov_key(n, d)` | `"1-up"` |

## The math

All values travel as floats from **−1.0 to +1.0**. Xbox triggers end up as 0..1 at the very end.

### Calibration – `apply_calibration(v, cal)`

```mermaid
xychart-beta
    title "Calibration with a center: two straight lines"
    x-axis "raw value from the device" [-0.9, -0.6, -0.3, 0.05, 0.4, 0.7, 0.95]
    y-axis "result" -1 --> 1
    line [-1, -0.68, -0.37, 0, 0.39, 0.72, 1]
```

- **With a center** (sticks): below the center, `(v − center) / (center − min)`; above it, `(v − center) / (max − center)`. So min → −1, center → 0, max → +1, even if the stick is not symmetric.
- **Without a center** (throttles, sliders): one straight line from min (−1) to max (+1).
- The result is clamped to −1..1.

The values are recorded by the editor's calibration dialog. The dialog reads `dev.raw_axis(i)`, the uncalibrated value. For the SpaceNavigator that value is deliberately *not* clamped, so the dialog can find ends beyond `max_raw`.

### Deadzone and invert – `Inputs.curve_input(src)`

```python
v = self.axis(dev, src["index"])                 # calibrated
dz = src.get("deadzone", 0.0)
if dz:
    v = 0.0 if abs(v) < dz else copysign((abs(v) - dz) / (1 - dz), v)
return -v if src.get("invert") else v
```

The deadzone does not just cut values off: everything outside it is **stretched** so the axis still reaches ±1. Otherwise a 10 % deadzone would also cost you 10 % of the travel.

### Curves – `apply_curve(v, curve)`

```mermaid
xychart-beta
    title "Presets: sign(v) * |v| ^ exponent  (right half shown)"
    x-axis "input" [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1]
    y-axis "output" 0 --> 1
    line [0, 0.03, 0.08, 0.15, 0.23, 0.33, 0.44, 0.57, 0.70, 0.84, 1]
    line [0, 0.01, 0.03, 0.07, 0.13, 0.22, 0.33, 0.46, 0.61, 0.79, 1]
    line [0, 0.18, 0.30, 0.41, 0.50, 0.59, 0.68, 0.77, 0.85, 0.92, 1]
    line [0, 0.28, 0.41, 0.52, 0.60, 0.68, 0.76, 0.82, 0.88, 0.94, 1]
```

From the top, at input 0.2: **Harder** (0.55), **Hard** (0.75), then **Soft** (1.6) and **Softer** (2.2) below. Linear would be the straight diagonal. An exponent above 1 makes the stick calmer around the center, and one below 1 makes it more sensitive there. `sign` keeps the left half a mirror image of the right half.

Custom curves are lists of points. `_linear_eval` finds the two points around `v` and interpolates between them. Below the first point or above the last one, the end value is used. The result is clamped to −1..1.

### Input and output range – `apply_ranges(v, src)`

Applied **after** the curve:

| Setting | Formula | Typical use |
|---|---|---|
| `range: "pos"` | `2 · max(0, v) − 1` | Use only the upper half of a stick as a full axis |
| `range: "neg"` | `2 · max(0, −v) − 1` | …the lower half, as a magnitude |
| `out_half: "pos"` | `(v + 1) / 2` → 0..1 | A throttle that should only drive *forward* |
| `out_half: "neg"` | `−(v + 1) / 2` → 0..−1 | …only *backward* |

With these you can, for example, put a throttle's travel on the positive half of an axis and a second lever on the negative half. Because inputs on one output axis are **added**, together they make one forward/backward axis.

### Putting it together – `Inputs.read(src)`

```python
if kind == "axis":
    return apply_ranges(apply_curve(self.curve_input(src), src.get("curve")), src)
```

That one line is the [whole chain](01-architecture.md#the-path-of-one-stick-movement). The editor's curve graph calls the same functions, so its preview always matches what is sent.

## Reading devices

### pygame joysticks – `JoyDevice`

A thin wrapper around `pygame.joystick.Joystick`. Values come from SDL, which updates them while pygame events are processed. That is why both programs call `pygame.event.get()` in every pass of their loop, even Play mode, which has no window.

`Inputs.refresh()` builds the `devices` dict. It runs at start, and again whenever SDL reports a device added or removed (`handle_event`). Devices are keyed by name, so your config keeps working when Windows renumbers them. Two devices with the same name become `"Name"` and `"Name #2"`. Which one gets ` #2` depends on the order SDL lists them in.

### The SpaceNavigator – `SpaceNavDevice`

```mermaid
stateDiagram-v2
    [*] --> NotFound : nothing found
    [*] --> Connected : opened
    NotFound --> Connected : poll() tries again every 2 s
    Connected --> Disconnected : read fails (unplugged)
    Disconnected --> Connected : poll() tries again every 2 s
    note right of Connected
        Every poll() reads up to 64 reports.
        Report 1 = move, 2 = rotate, 3 = buttons.
    end note
```

`try_open()` does the opening, and `_lost()` cleans up after a failed read and sets all values back to 0.

- `find_spacenav()` looks for vendor `0x046D` or `0x256F` with HID usage "multi-axis controller", and falls back to the product name.
- Reports are read **non-blocking**. Each `poll()` empties the queue, so the newest value wins.
- Some models send all six axes in report 1, others split them over reports 1 and 2. Both are handled.
- `raw_axis(i)` = `raw / max_raw`, with the small `spacenav.deadzone` removed. `axis(i)` is the same, clamped.

### `Inputs`

The one object the rest of the app talks to:

- `ordered()`: devices sorted by name, with the SpaceNavigator last. This is the order of the editor's left column.
- `read(src)`: the final value of one mapping, `0.0`/`False` if the device is not connected.
- `curve_input(src)`: the value as it goes into the curve, or `None`. The editor's curve graph uses it for the live dot.
- `missing_devices(cfg)`: devices the config uses that are not connected. Play mode lists them in its tray menu.

## Combining – `compute_outputs` and `compute_xbox`

These are pure functions: config + inputs in, plain dicts out. They do not touch any driver, which makes them easy to test.

```python
compute_outputs(cfg, inputs) == {
    1: {"axes": {"x": 0.42, ...}, "buttons": {1: True, ...}, "povs": {1: 9000}, "disabled": False},
}
compute_xbox(cfg, inputs) == {
    1: {"axes": {"lx": 0.42, "rt": 0.8}, "buttons": {"A": True}, "mapped": True, "disabled": False},
}
```

- **Axes:** sum of all sources, clamped to −1..1. **Xbox triggers:** each source goes from −1..1 to 0..1 first, then they are summed and clamped to 0..1.
- **Buttons:** `any(...)`
- **POVs** (vJoy): the four `"n-dir"` entries add their `(x, y)`, and `hat_to_pov` turns that into hundredths of a degree (0 = up, 9000 = right, −1 = centered). Two neighbors pressed together give a diagonal.

## Writing to vJoy

`VJoyOutput` opens a vJoy device only when it has something to send, and lets it go when it no longer has. This is what makes "Output: OFF" in the editor and "Pause" in Play mode release vJoy, so another program can use it.

```mermaid
flowchart LR
    S(( )) --> C([Closed])
    C -- "write() has<br/>something to send" --> O([Open])
    O -- "write() sends<br/>what changed" --> O
    O -- "nothing to send,<br/>or switched off" --> C
    C -- "opening fails" --> E([Error])
    O -- "sending fails" --> E
    E -- "3 s later" --> C
```

| Arrow | In the code |
|---|---|
| Closed → Open | `write()` sees an output with mappings that is enabled and not disabled. `_open()` opens it, and `_reset_all()` centers every axis and releases every button. |
| Open → Open | `write()` compares each value with `last` and only calls `set_axis` / `set_button` / `set_cont_pov` for changes. |
| Open → Closed | Nothing mapped any more, the output was disabled, `set_enabled(False)` (Output OFF / Pause), or `close()` at exit. `_release()` resets everything and calls `RelinquishVJD`. |
| Closed → Error | `_open()` fails: the device is not enabled in *Configure vJoy*, or another program (Joystick Gremlin, a second mapper) is using it. The reason is kept in `errors[vid]`. |
| Open → Error | A `set_*` call raised an exception. |
| Error → Closed | `retry_at`: the next attempt is 3 s later. |

Things worth knowing:

- **`status(vid)`** returns `("ok" | "off" | "error", message)`. The editor's tab dots and status line, and Play mode's tray menu, show this.
- **Device info is cached for 2 s** (`_refresh_info`): which axes exist, how many buttons and POVs. Asking the vJoy driver every pass would be slow.
- **Scaling:** `int(0x4000 + v * 0x3FFF)` turns −1..1 into 1..32767, with the center at 16384.
- When a mapping is removed, its axis is set back to the center and its button to released (the loop over `last` at the end of `write`). Without that, a removed button would stay pressed in the game.
- `global_error` is set once in `__init__` if pyvjoy or the driver is missing. In that case the output does nothing.

## Writing to Xbox pads

`XboxOutput` works the same way with `vgamepad`:

- A pad is **plugged in** (`vg.VX360Gamepad()`) while it has mappings, and **unplugged** by dropping the object (`_release`, `del pad`).
- `write` builds one tuple `state` from all values and buttons and compares it with `last[pid]`. Only a change is sent, followed by `pad.update()`.
- The `LT`/`RT` *buttons* fully press the triggers: `max(axis value, 1.0 if button)`.

## Try it yourself

`mapper_core` works without the editor. This prints the final value of every mapped vJoy axis, live:

```python
import time
import mapper_core as core       # first: it sets SDL options before pygame loads
import pygame

pygame.init()
pygame.joystick.init()
cfg = core.load_config()          # read-only: we never save
inputs = core.Inputs(cfg)
while True:
    pygame.event.get()            # lets SDL update the joystick values
    inputs.poll()                 # SpaceNavigator
    outs = core.compute_outputs(cfg, inputs)
    print({vid: {a: round(v, 2) for a, v in o["axes"].items()} for vid, o in outs.items()}, end="\r")
    time.sleep(0.05)
```

It sends nothing to vJoy, because no `VJoyOutput` is created.
