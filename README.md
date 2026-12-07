# Joystick Mapper

Combines your joysticks, throttles, 3Dconnexion SpaceNavigator and other game controllers into virtual **vJoy** devices or **Xbox 360** pads, for games that only support one controller.

- Several inputs on one output axis are **added together**, e.g. a stick twist and a SpaceNavigator on one axis.
- Per input: **invert**, **deadzone**, **response curve** (presets or your own points), and **input/output halves**.
- Hats are four buttons, so any button or hat direction can go to any output button or POV direction.
- Imports **Joystick Gremlin R13** profiles.

![Editor](docs/screenshot.png)

## Requirements

- Windows 10 or 11
- [Python 3.9–3.14](https://www.python.org/downloads/windows/), with **"Add python.exe to PATH"** ticked. If your Python is too new, the installer uses an older one or offers to install 3.14 next to it.
- [vJoy](https://github.com/BrunnerInnovation/vJoy/releases). After installing, open **Configure vJoy** and enable device 1 with the axes and buttons you need.
- Optional: [HidHide](https://github.com/nefarius/HidHide), to hide your real devices from games so they only see the virtual ones.

## Install

1. Unzip this folder somewhere permanent, e.g. `Documents\JoystickMapper`.
2. Double-click **`install.bat`**. It installs the Python packages, asks about Xbox support (installs ViGEmBus), creates the Start Menu entries, and checks your setup.

If you move the folder, run `install.bat` again.

## Start

- **Joystick Mapper** – the editor. While it is open it also feeds vJoy and the Xbox pads; **Output** turns that off.
- **Joystick Mapper - Play** – runs your saved mapping with only a tray icon. Use this while gaming. It reloads automatically when you save in the editor. Right-click the icon to open the editor, pause, or turn on **Start with Windows**.
- `play.bat` – like Play, with a console window for troubleshooting.

## Mapping

1. Pick an output tab at the top: **vJoy 1**, **Xbox 1**, … (**+** adds another Xbox pad).
2. On the left, move or press something, then click it to select it (blue).
3. **Axis:** click **+ Add** on an axis row in the middle column.
   **Button or hat direction:** pick the target button at the top right and click **Map**, or click a button cell in the middle and **+ Add** on the right.
4. The right column shows the output with all its inputs. For each input: **Invert**, **Curve**, **DZ** (deadzone), **Remove**.
5. Click **Save**.

**Curve editor:** click **Curve** on an input. Choose **Soft/Softer** (calmer around the center), **Hard/Harder** (quicker around the center), or click the graph to drag your own points (right-click removes one). **Input** and **Output** below the graph use only one half of the input or send to only one half of the output:

| Goal | Input | Output |
|---|---|---|
| Whole throttle travel → forward thrust only | Full | + half |
| Stick forward → axis A, back → axis B | + half / − half | + half |
| Stick forward → Xbox RT, back → LT | + half / − half | – |

**Calibrate** an axis that doesn't reach ±1 or isn't centered: right-click it on the left → **Calibrate...**, move it to both ends, let go, **Set center** (throttles: set **Has a center** to **no**), **Apply**, **Save**.

**More:**
- Right-click a tab to disable that output or delete its configuration. Right-click a device name on the left to delete its mappings.
- Right-click the spot next to an axis name in the middle column to give it an icon. Add your own pictures with **Open icon folder...**.
- Xbox sticks count up as positive. Flight sticks usually don't, so use **Invert** on Y axes.
- **Export...** saves a backup `.json`. **Import...** loads one, or a Joystick Gremlin `.xml` (macros, modes and conditions are skipped).

## Troubleshooting

- Run `python check_setup.py`. It lists what's missing.
- **A joystick is missing in the editor:** HidHide is hiding it. Add the `python.exe` that `check_setup.py` prints to HidHide's **Applications**.
- **"in use by another program":** Play mode, Joystick Gremlin, or another program is using that vJoy device. Only one program can feed it at a time.
- **The game sees inputs twice:** hide your real devices from the game with HidHide.
- **The editor doesn't start:** see `mapper_error.log` in this folder.

Want to change the code? Read the [code guide](docs/code/README.md).

## License

[MIT](LICENSE). vJoy, ViGEmBus, HidHide and the Python packages have their own licenses.
