# 6. Import, install and helper scripts

## gremlin_import.py – Joystick Gremlin profiles

`import_profile(path, cfg)` reads a Joystick Gremlin R13 profile (`.xml`) and writes its plain remaps into `cfg["vjoy"]`. It returns `(count, skipped)`, where `skipped` is a list of human-readable notes about what it could not take over.

Each box is an XML element of the profile, with an example of its attributes:

```mermaid
flowchart TD
    P["<b>profile</b>"] --> D["<b>device</b><br/>type = joystick, name = T.16000M"]
    D --> MO["<b>mode</b><br/>name = Default<br/>(only one mode is imported)"]
    MO --> IN["<b>axis</b> id = 1 / <b>button</b> id = 3 / <b>hat</b> id = 1"]
    IN --> C["<b>container</b><br/>type = basic<br/>(other types are skipped)"]
    C --> AS["<b>action-set</b>"]
    AS --> RM["<b>remap</b><br/>vjoy = 1, axis = 2"]
    AS --> RC["<b>response-curve</b> → <b>mapping</b><br/>control points"]
    RM --> OUT["cfg['vjoy']['1']['axes']['y']<br/>.append(source)"]
    RC -- "_curve(): invert?<br/>linear or bezier points" --> OUT
```

Details that are easy to get wrong:

- **Axis numbers differ.** Gremlin numbers axes by their HID usage (X = 1, Y = 2 … Dial = 8), but SDL numbers only the axes that exist, from 0. `axis_ids = sorted(...)` plus `axis_ids.index(iid)` translates one into the other.
- **Buttons and hats** count from 1 in Gremlin and from 0 here (`iid - 1`).
- **A whole hat** becomes four `hatdir` mappings, one per direction, like everywhere else in this app.
- **Response curves** (`_curve`): a two-point curve from (−1, 1) to (1, −1) is just **invert**. The identity curve is dropped. Anything else is kept as `{"type": "linear" | "bezier", "points": …}`.
- The editor (`App.do_import`) starts from a fresh config but **keeps** your calibration, SpaceNavigator settings, icons and "Show with center" choices, because Gremlin has none of those. Nothing is written to disk until you click **Save**.

## The installer – install.bat → install.ps1

`install.bat` only starts `install.ps1` with PowerShell (so a double-click works even when scripts are blocked). The PowerShell script does the real work:

```mermaid
flowchart TD
    S([install.bat]) --> FP["Find-Pythons<br/>py -3, py -3.20 … py -3.9, py -0p, python on PATH<br/>(not the Microsoft Store placeholder)<br/>sorted newest first"]
    FP --> TP{"Test-Packages<br/>pip install --dry-run --only-binary :all:<br/>is there a ready-made wheel for everything?"}
    TP -- "yes, for this Python" --> USE["use it<br/>write python_path.txt"]
    TP -- "no, try the next one" --> TP
    TP -- "none works" --> IM{"Python install manager<br/>available? (py install)"}
    IM -- yes --> ASK["offer: install Python 3.14 next to the others"] --> FP
    IM -- no --> FAIL["explain how to install Python 3.14 → exit 1"]
    USE --> PIP["pip install -r requirements.txt"]
    PIP --> XB{"Xbox support?<br/>-Xbox / -NoXbox / ask"}
    XB -- yes --> VG["pip install vgamepad<br/>(its setup installs the ViGEmBus driver)"]
    XB -- no --> SC
    VG --> SC["make_icon.py → icon.ico<br/>Start Menu shortcuts: editor + Play<br/>conhost --headless python.exe …"]
    SC --> CHK["check_setup.py — prints OK / NOTE / FAIL"]
```

Why so much effort to pick a Python? A brand-new Python version often has no ready-made `hidapi` package yet. pip would then try to compile it and fail without Visual C++. So the installer **asks pip first** (`--dry-run --only-binary`), and takes the newest Python for which everything installs cleanly.

**`python_path.txt`** remembers that choice. `play.bat` and `start_editor.bat` read it:

```bat
rem from play.bat
set "PY="
if exist python_path.txt set /p PY=<python_path.txt
if defined PY if exist "%PY%" (
    "%PY%" mapper_run.py %*
    goto done
)
where py >nul 2>nul && (py -3 mapper_run.py %*) || (python mapper_run.py %*)
```

Without it, `py -3` would pick the *newest* Python, which might be one without the packages. That gives `ModuleNotFoundError: No module named 'hid'` on machines with several Python versions.

The shortcuts also get the **AppUserModelID** `JoystickMapper.Editor` (the C# snippet inside the script). The editor window sets the same id (`set_taskbar_identity()` in `mapper_ui.py`), so a pinned shortcut and the running window share one taskbar button.

## check_setup.py

A standalone checklist, also run at the end of the installer. It checks the Python packages, the vJoy driver and its devices, ViGEmBus and vgamepad, whether HidHide is running, and which controllers and 3Dconnexion devices are visible. It exits with code 1 if anything essential is missing. Run it yourself any time:

```powershell
python check_setup.py
```

## make_icon.py

Renders `Icon.svg` at 16…256 px with pygame and writes a multi-size **`icon.ico`** by hand (`struct.pack`). It uses 32-bit bitmaps for the small sizes and PNG for 256 px. If you change `Icon.svg`, run it again (the installer also does).

## make_axis_icons.py and axis_icons/

The editor shows a small picture next to each output axis if you pick one (right-click the icon spot in the middle column). Pictures come from the **`axis_icons/`** folder: any PNG, SVG, JPG, BMP, GIF or WEBP file. The file name without its extension is the icon's name.

`make_axis_icons.py` draws the seven built-in ones (`Yaw`, `Pitch`, `Roll`, `Strafe left-right` …) as tiny 3D ribbons:

- A small 3D model: points in space with x to the right, y up and z toward you, rotated by `view()` (turn, then tilt) and projected with a little perspective by `proj()`.
- `ribbon()` builds a band from samples along a path and shades each piece by its angle to a light from the upper left (`shade()`).
- Everything is drawn 4× larger and scaled down smoothly.

```powershell
python make_axis_icons.py      # rewrites only its own seven files; your own pictures stay
```

The editor rescans the folder every time you open the icon menu (`refresh_icons()`), so new files show up without a restart.
