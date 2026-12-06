# Joystick Mapper

Joystick Mapper combines several game controllers into virtual ones. It works with joysticks, throttles, a 3Dconnexion
SpaceNavigator and any other game controller Windows sees.

- **Outputs:** vJoy devices (and virtual Xbox 360 controllers for games that only support XInput).
- **Merge inputs:** several inputs on one output axis are **added together**. For example, a stick twist and a SpaceNavigator can share one axis.
- **Axis calibration:** right-click an input axis to calibrate its ends and center.
- **Per-input settings:** invert, response curve, deadzone, input half (`In`) and output half (`Out`). With these you can, for example, split a stick axis onto two outputs or use a full throttle travel as forward-only thrust.
- **Buttons and hats:** a hat or D-pad is simply four buttons (↑ → ↓ ←), on the inputs and on the outputs. Map any button or hat direction to a vJoy button, a direction of a vJoy POV hat, or an Xbox button (the D-pad is UP/DOWN/LEFT/RIGHT). Two neighbouring directions pressed together give a diagonal. You can also map all buttons and hats of a device in one click.
- **3Dconnexion SpaceNavigator** support. Its axes are read directly, because Windows reports them as values that keep adding up.
- **Gremlin import:** imports **Joystick Gremlin R13 profiles**, including axis curves.
- **Live editor:** every input and output shows a live bar. To map, select an input and click **+ Add** at the output you want.

![Editor](docs/screenshot.png)

## Requirements

- Windows 10 or 11.
- [Python 3.9 to 3.14](https://www.python.org/downloads/windows/). During setup, tick **"Add python.exe to PATH"**. Brand-new Python versions sometimes lack ready-made packages (for example `hidapi` for 3.15). The installer then uses an older Python you have, or offers to install 3.14 next to it.
- **vJoy driver.** For Windows 10/11, use the signed build from
  [BrunnerInnovation/vJoy](https://github.com/BrunnerInnovation/vJoy/releases). Older fallback: [jshafer817/vJoy 2.1.9.1](https://github.com/jshafer817/vJoy/releases).
  After installing it, open **Configure vJoy** and enable device 1 (more if you like) with the axes and buttons you need.
- Optional: **ViGEmBus** for the Xbox 360 output. The installer offers to set it up.
- Optional: **[HidHide](https://github.com/nefarius/HidHide)** to hide your real devices from games, so the game only sees the virtual ones.

## Install

1. Download this folder (on GitHub: **Code → Download ZIP**) and unzip it somewhere permanent, for example `Documents\JoystickMapper`.
2. Double-click **`install.bat`**. It does four things:
   - installs the Python packages (`hidapi`, `pyvjoy`, `pygame-ce`, `pystray` and `Pillow` for the tray icon, optionally `vgamepad`)
   - asks whether you want Xbox controller support
   - creates two Start Menu entries: **Joystick Mapper** and **Joystick Mapper - Play**
   - checks vJoy, ViGEmBus, HidHide and your devices, and tells you what's missing

If you move the folder later, run `install.bat` again so the shortcuts point to the new place.

## Use

| Start | What it does |
|---|---|
| **Joystick Mapper** (Start Menu) or `start_editor.bat` | Opens the editor. While the editor is open it also sends your mapping to vJoy and the Xbox pads. The **Output** button turns that off. |
| **Joystick Mapper - Play** (Start Menu) | Runs your saved mapping without the editor, with only a **tray icon** (next to the clock). When you click **Save** in the editor, it reloads the mapping automatically. |
| `play.bat` | The same, plus a console window that shows what's happening. Useful for troubleshooting. |

**Play's tray icon:** hover it to see whether it's running. Right-click it for:
- the status of each vJoy device and Xbox pad
- **Open editor**: Play pauses while the editor is open and picks up your saved changes when you close it. Double-clicking the icon does the same.
- **Pause output**
- **Reload config**
- **Start with Windows**: tick it to start Play, quietly in the tray, whenever you log in. It's stored in your user's Windows startup list, and **Task Manager → Startup apps** shows it as well. Untick it before you delete the folder.
- **Quit**

The icon turns gray while nothing is being sent. Errors such as "in use by another program" pop up as a notification. Only one copy of Play runs at a time.

### Mapping
The editor has three columns:

| Column | What it shows |
|---|---|
| **Inputs** (left) | every device, axis, button and hat direction, with live values. `×2` means that input feeds two outputs of the selected tab; buttons mapped on that tab are shaded lighter. |
| **Overview** (middle) | every output of the selected vJoy / Xbox tab in one compact list: axes with live bars, then a grid of buttons followed by the four directions of each POV hat (`1↑ 1→ 1↓ 1←`), like the hats after the buttons on the left. `×2` means two inputs feed that output. |
| **Details** (right) | the output you clicked in the overview, with all its inputs and their settings. The overview row you clicked and everything the details column shows for it sit on one joined, outlined background, so you can see which output is shown. |

1. On the left, move or press something on a device. That input lights up. Click it to select it; click it again to unselect it.
2. At the top, pick a tab: **vJoy 1, vJoy 2, …** or **Xbox 1, …**. **+** adds another Xbox pad.
3. Map the selected input:
   - **Axes:** click **+ Add** on the row you want in the overview.
   - **Buttons and hat directions:** choose the target button at the top of the details column and click **Map**. Or click a button cell or a POV direction (↑ → ↓ ←) in the overview and click **+ Add** in the details column. Clicking an output in the overview opens it in the details column; clicking it again closes it.
4. The output you added to opens in the details column. Click any row or button cell in the overview to open it there. Adjust each mapped input: **Invert**, **Curve** (opens the curve editor, which also has **Input** and **Output** range), **DZ** (deadzone), or **Remove** it.
5. Click **Save**. Your mapping is stored in `mapper_config.json` in this folder. If you close the editor with unsaved changes, it asks whether to save them first.

The selected input is shown in **blue** everywhere:
- its row on the left
- the **+ Add** / **Map** buttons that would add it
- a blue marker on the overview rows it's already on
- its own mapping rows in the details column

Clicking an input that's already mapped opens the first output it's on.

Output bars are **green** while that output is actually being sent and **gray** otherwise.

**Axis icons:** you can put a small icon next to an output axis to show what it controls, and the details column names it. To pick or change it, click "Set icon" (or the icon) at the top of the details column or right-click the icon (or the spot just right of the axis name) in the middle. This works on vJoy devices and Xbox pads and is saved with your mapping; axes have no icon until you pick one. The menu lists every picture in the `axis_icons` folder (PNG, SVG, JPG, BMP, GIF or WEBP), named after the file. The folder comes with 3D arrows for yaw, pitch, roll, strafing and forward/back. To add your own, choose "Open icon folder..." in the menu and drop pictures in; they appear the next time you open the menu. Pictures are scaled to fit 28 × 20 pixels, so a wide picture with a transparent background works best. `make_axis_icons.py` redraws our arrows and leaves your own pictures alone.

**Curves:** the **Curve** button on a mapped axis input (with the little curve symbol) opens its curve editor below it. The graph shows the input going in (left to right) and what is sent (bottom to top), with a dot where the input is right now (green while it is being sent). Pick **Linear**; **Soft** or **Softer** for finer control around the center (the stick reacts less there, more toward the ends); **Hard** or **Harder** for the opposite (quick reaction around the center); or click the graph to make it **Custom**: drag the points, click an empty spot to add one, right-click a point to remove it. With **Mirror** on, the left half follows the right half, so the stick behaves the same both ways. Below the graph, **Input** picks which part of the input is used (**Full**, or only its **+ half** or **- half**, stretched to the whole range), and **Output** squeezes it into one half of the output axis (Xbox triggers only have Input). When either is not Full, a green line in the graph shows what is actually sent. Click the Curve button again to close the editor.

**Show with center:** the check box next to the icon picks how an output axis bar is drawn. On (the default), the bar fills from the middle in both directions, like a stick. Off, it fills from the left, from empty at -1 to full at +1, which suits throttles and sliders. It only changes the display, not what is sent, and it is saved with your mapping. Xbox triggers always fill from the left.

To switch off a single vJoy device or Xbox pad, open its tab and click **vJoy 1: enabled** (top right, under **Output**) so it reads **disabled**. Its mappings are kept, but nothing is sent and the device is released, so another program can use it. Disabled tabs are grayed out with a hollow dot. Click **Save** so **Joystick Mapper - Play** also skips it. The big **Output** button still switches everything off at once, but only for the editor window.

### Deleting a device's configuration
Right-click a device to delete its whole configuration. You are asked to confirm, and nothing is written to disk until you click **Save**.
- **An output tab** (vJoy 1, Xbox 1, …) → **Delete configuration** removes every mapping of that output. The same menu can also open, enable or disable it.
- **An input device's name** on the left → **Delete configuration** removes all of that device's mappings from every output, plus its calibration.
- Devices that still have mappings but aren't plugged in are listed in red at the bottom of the left side, so you can delete them the same way.

### Calibrating an axis
If an axis doesn't reach -1/+1 or isn't at 0 when you let go, right-click it on the left and choose **Calibrate...**
1. Move the axis all the way to both ends a few times.
2. Let go of it and click **Set center**. For throttles and sliders, set **Has a center** to **no** instead.
3. Check the **Result** bar, click **Apply**, then **Save**.

Calibrated axes show **cal** next to their name. Right-click → **Reset calibration** removes it. Calibration belongs to the input, so it applies to every output that input is mapped to.

### Input and output halves
| Goal | In | Out |
|---|---|---|
| Full throttle travel → forward thrust only | full | + half |
| Split a stick axis: forward → axis A | + half | + half |
| … and back → axis B | - half | + half |
| Stick forward → Xbox RT, back → LT | + half / - half | (trigger) |

### Xbox controller output
- **Sticks** go from -1 to +1. **Triggers** go from 0 to 1.
- Xbox sticks count "up" as positive. Flight sticks usually report "forward" as negative, so use **Invert** on Y axes if needed.
- Up to 4 virtual pads. Click **+** next to the tabs for the next one. It keeps its tab once it has a mapping; if you leave it empty, it disappears again. **+** shows up once every pad has mappings.
- A pad is plugged in only while it has mappings and output is on.

### Import and export
- **Export...** (at the bottom) saves the configuration as the editor shows it, including unsaved changes, to a `.json` file of your choice. Use it as a backup, or to try different setups.
- **Import...** with such a `.json` file replaces the current configuration. You are asked first, and nothing is written until you click **Save**.
- **Import...** with a Joystick Gremlin `.xml` profile also replaces the current mappings, after asking (see below). Calibration and SpaceNavigator settings are kept, because Gremlin profiles have none.

### Joystick Gremlin import
Click **Import...** and pick your `.xml`. It imports these remaps, including response curves:
- axis → vJoy axis
- button → vJoy button
- hat → POV hat (as its four directions)

It doesn't import macros, modes or conditions. Check the axes afterwards: Gremlin and this tool number some axes differently.

## Troubleshooting

- **First, run** `python check_setup.py`. It lists what's missing.
- **A joystick doesn't appear in the editor:** HidHide is probably hiding it. In the HidHide configuration, add the `python.exe` that `check_setup.py` prints to **Applications**. Also the `pythonw.exe`.
- **"in use by another program" on a vJoy tab:** Joystick Gremlin, or a second copy of the mapper (Play mode), is using that vJoy device. Only one program can feed a vJoy device at a time.
- **The editor doesn't start:** an error message appears and is also written to `mapper_error.log`. To see all output, open a terminal in this folder and run `python mapper_ui.py`.
- **The game sees inputs twice:** hide your real devices (and vJoy, if you only use the Xbox output) from the game with HidHide.

## Files

| File | Purpose |
|---|---|
| `mapper_ui.py` | Editor |
| `mapper_run.py` | Play mode (tray icon, no window; `--no-tray` for console only) |
| `mapper_core.py` | Shared engine: devices, curves, vJoy and Xbox output |
| `gremlin_import.py` | Joystick Gremlin profile import |
| `check_setup.py` | Setup diagnostics |
| `Icon.svg` / `icon.ico` / `make_icon.py` | App icon. `make_icon.py` builds `icon.ico` for the shortcuts from the SVG. |
| `install.bat` / `install.ps1` | Installer |
| `mapper_config.json` | mappings (created when you save; not shared via git) |

## License

[MIT](LICENSE). vJoy, ViGEmBus, HidHide and the Python packages used here have their own licenses.
