# Joystick Mapper – code guide

This folder is for people who want to **read and change the code**. The main [README](../../README.md) explains how to *use* the app. These pages explain how it *works*.

The diagrams are written in [Mermaid](https://mermaid.js.org/). GitHub draws them right on the page, and so do VS Code (with a Mermaid extension), Obsidian and most other Markdown viewers.

## Reading order

| # | Page | What you learn |
|---|------|----------------|
| 1 | [Architecture](01-architecture.md) | The three programs, how the files depend on each other, and the path of one stick movement from your hand to the game |
| 2 | [The configuration file](02-config-format.md) | Everything in `mapper_config.json`: every key, every field of a mapping |
| 3 | [mapper_core.py](03-core.md) | Devices, calibration, deadzone, curves, combining inputs, writing to vJoy and Xbox pads |
| 4 | [mapper_ui.py – the editor](04-editor.md) | How the editor draws itself 60 times a second, handles clicks, and where each part of the screen comes from |
| 5 | [mapper_run.py – Play mode](05-play-mode.md) | The tray program you run while gaming |
| 6 | [Import, install and helper scripts](06-import-install-tools.md) | Gremlin import, the installer, the launchers, the icon scripts |
| 7 | [Recipes](07-recipes.md) | Step-by-step changes: add a curve preset, a setting, a color, a menu item… and how to test without breaking your mapping |

If you only have ten minutes: read [Architecture](01-architecture.md), then pick a recipe from [Recipes](07-recipes.md) and follow the links from there.

## The files at a glance

```
JoystickMapper/
├── mapper_core.py        the engine: devices, math, outputs (no drawing)
├── mapper_ui.py          the editor window (pygame), uses mapper_core
├── mapper_run.py         Play mode: tray icon + the same engine, no window
├── gremlin_import.py     reads Joystick Gremlin .xml profiles
├── check_setup.py        prints what is installed and what is missing
├── make_icon.py          Icon.svg -> icon.ico
├── make_axis_icons.py    draws the 3D arrow pictures in axis_icons/
├── axis_icons/           pictures the editor can show next to output axes
├── install.bat/.ps1      installer: picks a Python, installs packages, makes shortcuts
├── start_editor.bat      starts the editor without a console
├── play.bat              starts Play mode with a console
├── requirements.txt      Python packages
├── Icon.svg / icon.ico   app icon (also the faint logo in the editor's corner)
└── mapper_config.json    YOUR mapping (not in git, made by the editor's Save)
```

## Words used in the code

| Word | Meaning |
|------|---------|
| **input** / **source** / `src` | One physical thing you can move or press: "T.16000M axis 1", "button 5", "hat 1 up". In the config it is a small dict, see [the config page](02-config-format.md#a-mapping-the-source-dict). |
| **output** / **target** | A virtual device the game sees: a **vJoy** device (1–16) or a virtual **Xbox** 360 pad (1–4). |
| **mapping** | An input attached to one output axis, button or POV direction. One output can have several inputs: axes are **added up**, buttons are **OR-ed**. |
| `kind` | Either the input kind (`"axis"`, `"button"`, `"hatdir"`, `"hat"`) or the output tab (`"vjoy"`, `"xbox"`). |
| `vid` | The number of the output being edited: the vJoy id, or the Xbox pad number. |
| **focus** | The output the editor shows in its right column, e.g. `("axes", "x")`. |
| **selected** | The input you clicked in the left column (drawn blue). |
| **hatdir** | One direction of a hat switch, used like a button. Hats are always mapped as four buttons. |
| **POV** | vJoy's name for a hat. Stored as four directions, `"1-up"`, `"1-right"`… |
| **dirty** | The editor has changes that are not saved yet. |
