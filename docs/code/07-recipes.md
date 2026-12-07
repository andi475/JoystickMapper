# 7. Recipes

Small, complete changes you can make to learn the code. Each one says which files to touch and why.

- [Before you start: protect your mapping](#before-you-start-protect-your-mapping)
- [Run and debug](#run-and-debug)
- [Look at the editor without a screen (screenshots from a script)](#look-at-the-editor-without-a-screen)
- [Use the engine in your own script](#use-the-engine-in-your-own-script)
- [Add a curve preset](#add-a-curve-preset)
- [Change a color or a spacing](#change-a-color-or-a-spacing)
- [Add a new setting to every axis input (example: Gain)](#add-a-new-setting-to-every-axis-input-example-gain)
- [Add an item to a right-click menu](#add-an-item-to-a-right-click-menu)
- [Make a reusable check box](#make-a-reusable-check-box)
- [Add a dialog](#add-a-dialog)
- [Support a new kind of input device](#support-a-new-kind-of-input-device)

---

## Before you start: protect your mapping

The editor always reads and saves **`mapper_config.json`** in the program folder. While you experiment, keep a copy:

```powershell
Copy-Item mapper_config.json mapper_config.backup.json
```

To go back, copy it the other way. (Or use **Export…** in the editor, and **Import…** to restore.)

## Run and debug

| Goal | Do this |
|---|---|
| See `print()` output and tracebacks of the editor | Run `python mapper_ui.py` in a terminal, not the Start Menu shortcut (that one hides the console) |
| …of Play mode | `play.bat`, or `python mapper_run.py --no-tray` |
| The editor crashed at start | Read `mapper_error.log` in the program folder (written by `fatal()`) |
| A device or driver is missing | `python check_setup.py` |
| Which Python do the launchers use? | The path in `python_path.txt` (written by the installer) |

Use the **same Python** that the installer picked (the one in `python_path.txt`), because that one has the packages. In a terminal:

```powershell
& (Get-Content python_path.txt) mapper_ui.py
```

> **Only one program can feed vJoy.** If Play mode is running, the editor shows vJoy as "in use". Pause Play mode or quit it while you work on the editor, or switch the editor's **Output** off.

## Look at the editor without a screen

pygame can draw into memory instead of a window. That is perfect for checking a layout change quickly, or at several window sizes. Save this as e.g. `shot.py` *outside* the program folder, and run it with the program folder as its argument:

```python
import copy, os, sys, time
os.environ["SDL_VIDEODRIVER"] = "dummy"          # no window: draw into memory
sys.path.insert(0, sys.argv[1])                  # the program folder
import pygame, mapper_ui

app = mapper_ui.App()
app.cfg = copy.deepcopy(app.cfg)                 # work on a copy …
app.inputs.set_config(app.cfg)
app.save = lambda: None                          # … that can never be saved
app.out.write = lambda outputs: None             # and don't touch vJoy

for size in [(1480, 900), (1140, 640)]:          # normal and smallest window
    app.screen = pygame.display.set_mode(size)
    app.set_vid(1, "vjoy")
    app.set_focus(("axes", "x"))                 # show vJoy X in the details
    for _ in range(2):                           # 2 frames: the focus shape needs one more
        app.inputs.poll()
        app.outputs = mapper_ui.compute_outputs(app.cfg, app.inputs)
        app.xbox_outputs = mapper_ui.compute_xbox(app.cfg, app.inputs)
        app.draw_frame(time.monotonic())
    pygame.image.save(app.screen, f"shot_{size[0]}x{size[1]}.png")
```

```powershell
python shot.py C:\path\to\JoystickMapper
```

You can also **click** from a script: set `app.mouse_override = (x, y)`, draw a frame, then call the callback of the topmost hit that contains the point:

```python
def click(pos):
    app.mouse_override = pos
    app.draw_frame(time.monotonic())
    for rect, fn in reversed(app.hits):          # topmost first, like App.run does
        if rect.collidepoint(pos):
            return fn()
```

## Use the engine in your own script

`mapper_core` needs no window. The [example at the end of the core page](03-core.md#try-it-yourself) prints every mapped axis live. From there it is a small step to your own experiments, for example logging a stick's values to find a good deadzone.

---

## Add a curve preset

**Files:** `mapper_core.py` (and perhaps `mapper_ui.py`)

1. Add a `(name, exponent)` pair to `PRESET_CURVES`:
   ```python
   PRESET_CURVES = [("Linear", None), ("Soft", 1.6), ("Softer", 2.2), ("Softest", 3.0),
                    ("Hard", 0.75), ("Harder", 0.55)]
   ```
2. That's it for the math: `apply_curve` looks the name up, and the editor makes a button for every entry.
3. The curve editor's preset column gets one button taller. Its minimum height is the `224` in `curve_editor_height` and in `curve_editor` (`max(gs, 224)`). Add 28 per extra button to both, otherwise the Input row overlaps the last buttons in a small window.

Want a curve that is not a simple power? Use a custom curve (points) in the editor, or add a new `"type"` in `apply_curve`.

## Change a color or a spacing

**File:** `mapper_ui.py`, the constants near the top.

- Colors are RGB tuples with a comment saying where each is used, e.g. `SELECT = (104, 156, 224)` for everything blue. Changing a constant changes every place that uses it.
- Spacing: `ROW_H` (input rows), `SRC_GAP` (between mapped inputs), `FRAME_PAD` (inside the blue frame), `COL_GAP` (between the middle and right column).
- To see a color on the screen, search the file for its name.

Then take a screenshot with [the script above](#look-at-the-editor-without-a-screen) at both window sizes.

## Add a new setting to every axis input (example: Gain)

Let's add **Gain**: multiply an input by 0.5, 1, 1.5 or 2. This touches every layer, so it is the best tour of the code.

```mermaid
flowchart LR
    CFG["config<br/>src['gain'] = 1.5"] --> CORE["mapper_core.apply_ranges<br/>v = clamp(v · gain)"]
    CORE --> PLAY["Play mode and the editor's output<br/>(automatic: both call Inputs.read)"]
    CORE --> PREV["curve graph and Curve button symbol<br/>(automatic: both call apply_ranges)"]
    UI1["mapper_ui: GAINS + cycle_gain()"] --> CFG
    UI2["mapper_ui: axis_specs() — the button"] --> UI1
```

**1. The math** in `mapper_core.py`, at the end of `apply_ranges` (everything after the curve lives there, and the editor's preview uses it too):

```python
GAINS = [1.0, 1.5, 2.0, 0.5]   # near the other constants

def apply_ranges(v, src):
    ...                         # existing code
    gain = src.get("gain", 1.0)
    if gain != 1.0:
        v = max(-1.0, min(1.0, v * gain))
    return v
```

A missing `"gain"` key means 1.0, so every existing config keeps working unchanged.

**2. The action** in `mapper_ui.py`, next to `cycle_deadzone` (import `GAINS` from `mapper_core` at the top):

```python
def cycle_gain(self, src):
    cur = src.get("gain", 1.0)
    nxt = GAINS[(GAINS.index(cur) + 1) % len(GAINS)] if cur in GAINS else 1.0
    if nxt == 1.0:
        src.pop("gain", None)          # keep the file clean: no key for the default
    else:
        src["gain"] = nxt
    self.changed(f"Gain: {nxt:g}x")    # marks unsaved, shows the status text
```

**3. The button** in `axis_specs`. Each entry is `(width, label, callback, active)`:

```python
(70, f"Gain {src.get('gain', 1.0):g}x", lambda s_=src: self.cycle_gain(s_), src.get("gain", 1.0) != 1.0),
```

The row wraps to a new line by itself when the column is too narrow (`axis_setting_lines`).

**4. Optional:** in `curve_editor`, add `or src.get("gain", 1.0) != 1.0` to the `ranged = …` line, so the green "what is sent" line also appears for a gain.

**5. Document it** in the [config page](02-config-format.md#a-mapping-the-source-dict) and in the main README.

## Add an item to a right-click menu

**File:** `mapper_ui.py`. Menus are lists of `(label, callback, enabled)`. Example: add **Invert everywhere** to the axis menu on the left, to flip this input in every mapping:

```python
def open_axis_menu(self, src, pos):
    cal = self.inputs.calibration(src["dev"], src["index"])
    self.menu = {"pos": pos, "items": [
        ("Select", lambda: self.select(src), True),
        ("Calibrate...", lambda: self.open_calibration(src), True),
        ("Reset calibration", lambda: self.reset_calibration(src), cal is not None),
        ("Invert everywhere", lambda: self.invert_everywhere(src), True),      # new
    ]}

def invert_everywhere(self, src):
    n = 0
    for _, _, out in all_outputs(self.cfg):
        for srcs in out["axes"].values():
            for s in srcs:
                if input_key(s) == input_key(src):
                    s["invert"] = not s.get("invert", False)
                    n += 1
    self.changed(f"Inverted {n} mapping{'s' if n != 1 else ''}")
```

Note the use of `all_outputs` and `input_key`: those two helpers make most "for every mapping of this input" code short.

For anything that deletes, go through `self.confirm(pos, question, fn)` first.

## Make a reusable check box

"Show with center" and "Mirror" draw the same small check box with copied code. A helper method removes the copies and is a nice first refactoring:

```python
def checkbox(self, x, y, label, on, fn, area):
    """A small square (filled when on) and a label; the whole thing is clickable. Returns its width."""
    box = pygame.Rect(x, y + 5, 11, 11)
    if on:
        pygame.draw.rect(self.screen, ACCENT, box, border_radius=2)
    else:
        pygame.draw.rect(self.screen, DIM, box, 1, border_radius=2)
    w = 19 + self.text(label, (x + 19, y), self.small, DIM)
    self.click_area(pygame.Rect(x - 4, y - 4, w + 8, 26), fn, area)
    return w
```

Then replace the two copies (search for `border_radius=2)` in `draw_details` and `curve_editor`) with calls to it. Check with screenshots that they still look the same.

## Add a dialog

**File:** `mapper_ui.py`. Follow `draw_quit_dialog`:

1. A state attribute in `__init__`, e.g. `self.about = False`.
2. A drawing method that **first** adds a full-window hit that does nothing. That makes it modal:
   ```python
   def draw_about(self):
       W, H = self.size()
       self.hits.append((pygame.Rect(0, 0, W, H), lambda: None))   # block clicks behind it
       dim = pygame.Surface((W, H), pygame.SRCALPHA); dim.fill((0, 0, 0, 150))
       self.screen.blit(dim, (0, 0))
       box = pygame.Rect((W - 420) // 2, (H - 160) // 2, 420, 160)
       chamfer(self.screen, PANEL, box, border_radius=8)
       chamfer(self.screen, CARD_EDGE, box, 1, border_radius=8)
       self.text("Joystick Mapper", (box.x + 20, box.y + 16), self.big)
       self.button(pygame.Rect(box.right - 110, box.bottom - 50, 90, 32), "Close",
                   lambda: setattr(self, "about", False))
   ```
3. Call it from `draw_overlay`, which runs last, so the dialog is on top:
   ```python
   if self.about:
       self.draw_about()
   ```
4. Open it from somewhere, e.g. a button in `draw_bottom`: `lambda: setattr(self, "about", True)`.
5. Let **Esc** close it: in `run`, where `KEYDOWN` / `K_ESCAPE` is handled.
6. `hover()` skips elements behind a dialog. Add your flag to its first condition (next to `self.calib` and `self.quit_dialog`) so buttons behind the dialog don't light up.

## Support a new kind of input device

**File:** `mapper_core.py`. Devices are "duck-typed": anything with the right methods works.

1. Write a class with the same interface as `JoyDevice`:
   `id`, `name`, `connected`, `error`, `num_axes`, `num_buttons`, `num_hats`, and `axis(i)`, `raw_axis(i)`, `button(i)`, `hat(i)`, `axis_label(i)`. If it needs reading every pass, also add `poll()`.
2. Create it in `Inputs.__init__`, add it in `Inputs.refresh` (`devs[...] = ...`), and call its `poll()` from `Inputs.poll`.
3. If Windows also shows it as a normal joystick (with wrong values), add a part of that name to `HIDDEN_NAME_PARTS`.

`SpaceNavDevice` is the complete example: it reads raw HID reports, reconnects by itself, and has its own axis names.
