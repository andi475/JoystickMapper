# 1. Architecture

## What the app does, in one picture

Games usually support only one joystick. Joystick Mapper reads **all** your real devices and sends a combined result to **virtual** devices, which the game sees as ordinary controllers.

```mermaid
flowchart LR
    subgraph real["Your real devices"]
        J1["Joystick<br/>(T.16000M …)"]
        J2["Throttle<br/>(TWCS …)"]
        SN["SpaceNavigator<br/>(3D mouse)"]
    end

    subgraph mapper["Joystick Mapper (Python)"]
        IN["Read inputs<br/>pygame / SDL + hidapi"]
        MATH["Calibrate · deadzone · invert<br/>curve · ranges · sum"]
        OUT["Write outputs<br/>pyvjoy + vgamepad"]
        IN --> MATH --> OUT
    end

    subgraph drivers["Virtual-device drivers"]
        VJ["vJoy devices 1–16"]
        VG["ViGEmBus<br/>virtual Xbox 360 pads 1–4"]
    end

    GAME["🎮 Game"]
    CFG[("mapper_config.json")]

    J1 --> IN
    J2 --> IN
    SN -- "raw HID" --> IN
    OUT --> VJ --> GAME
    OUT --> VG --> GAME
    CFG -. "which input goes where,<br/>and how" .-> MATH
```

Three things to notice:

- **The SpaceNavigator is read differently.** Windows' normal joystick view of it is broken (it adds values up), so the code opens it as a raw HID device with the `hid` package. All other devices go through pygame (which uses SDL).
- **The configuration file is the contract.** The editor writes it, and Play mode reads it. Nothing else is shared between the two programs.
- **The game never talks to the mapper.** It only sees the virtual devices. Tools like HidHide can hide the real devices from the game so it does not see them twice.

## Three programs, one engine

There are two programs you run, plus an installer. Both programs use the same engine, `mapper_core.py`.

```mermaid
flowchart TB
    subgraph run["What you start"]
        ED["<b>Editor</b><br/>mapper_ui.py<br/><i>start_editor.bat / Start Menu</i>"]
        PL["<b>Play mode</b><br/>mapper_run.py<br/><i>play.bat / Start Menu</i>"]
        INS["<b>Installer</b><br/>install.bat → install.ps1"]
    end

    CORE["<b>mapper_core.py</b><br/>config · devices · curves · outputs"]
    GI["gremlin_import.py"]
    CHK["check_setup.py"]
    MI["make_icon.py"]
    CFG[("mapper_config.json")]
    PP[("python_path.txt")]

    ED --> CORE
    ED --> GI --> CORE
    PL --> CORE
    PL -- "'Open editor' starts it<br/>as a child process" --> ED
    ED -- "Save" --> CFG
    CFG -- "load + reload when the file changes" --> PL
    INS --> CHK
    INS --> MI
    INS -- "writes the chosen Python" --> PP
    PP -. "read by" .-> BAT["play.bat<br/>start_editor.bat"]
```

| Program | File | Window? | Writes the config? | Sends to vJoy / Xbox? |
|---|---|---|---|---|
| Editor | `mapper_ui.py` | yes, pygame | yes (Save, Export) | yes, while **Output: ON** |
| Play mode | `mapper_run.py` | no, tray icon | never | yes, unless paused |
| Installer | `install.ps1` | console | no | no |

**Only one program may own a vJoy device at a time.** That is why Play mode switches its output off while it has the editor open (see [Play mode](05-play-mode.md#handing-over-to-the-editor)), and why the editor has an **Output** button.

## How the modules depend on each other

Arrows mean "imports". `mapper_core` imports no other module of the project, so you can use it on its own in a small script (see [Recipes](07-recipes.md#use-the-engine-in-your-own-script)).

```mermaid
flowchart LR
    UI[mapper_ui.py] --> CORE[mapper_core.py]
    UI --> GI[gremlin_import.py]
    GI --> CORE
    RUN[mapper_run.py] --> CORE

    CORE --> pygame
    CORE --> hid["hid (hidapi)"]
    CORE -. "imported by VJoyOutput" .-> pyvjoy
    CORE -. "imported by XboxOutput" .-> vgamepad
    UI --> pygame
    UI -. "only for file dialogs" .-> tkinter
    RUN --> pystray
    RUN --> PIL["PIL (Pillow)"]
```

`pyvjoy` and `vgamepad` are imported inside `VJoyOutput.__init__` and `XboxOutput.__init__`. If one is missing, that output shows an error and the rest of the app still works.

> **Import order matters.** `mapper_core` sets two SDL environment variables *before* it imports pygame. `SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS` lets the app read joysticks while its window is not in front. That is why `mapper_ui.py` and `mapper_run.py` import `mapper_core` first, before pygame.

## The path of one stick movement

This is the most important picture in this guide. When you move a stick, this happens to its value. Every step is a small function in `mapper_core.py`.

```mermaid
flowchart TD
    A["Device reports a raw value<br/><code>JoyDevice.raw_axis</code> / <code>SpaceNavDevice.raw_axis</code>"]
    B{"Calibrated?<br/><code>cfg['calibration']</code>"}
    B1["<code>apply_calibration</code><br/>recorded min/center/max → −1..1"]
    B2["<code>dev.axis</code><br/>clamped to −1..1"]
    C["<b>Deadzone</b> — values near 0 become 0,<br/>the rest is stretched back to reach ±1"]
    D["<b>Invert</b> — flip the sign"]
    E["<b>Curve</b> <code>apply_curve</code><br/>preset exponent, or custom points"]
    F["<b>Input / Output range</b> <code>apply_ranges</code><br/>use one half of the input, send to one half of the output"]
    G["<b>Sum</b> all inputs mapped to this output axis<br/>then clamp to −1..1 <code>compute_outputs</code>"]
    H1["vJoy: scale to 1..32767<br/><code>VJoyOutput.write</code>"]
    H2["Xbox: stick −1..1, trigger 0..1<br/><code>compute_xbox</code> → <code>XboxOutput.write</code>"]

    A --> B
    B -- yes --> B1 --> C
    B -- no --> B2 --> C
    C --> D --> E --> F --> G
    G --> H1
    G --> H2

    subgraph read["Inputs.read(src) — one mapping"]
        direction TB
        C
        D
        E
        F
    end
    subgraph cin["Inputs.curve_input(src)"]
        direction TB
        B
        B1
        B2
    end
```

Buttons are simpler: `Inputs.read` returns `True`/`False`, and an output button is pressed if **any** of its inputs is pressed. A hat direction (`hatdir`) is "pressed" when the hat points that way. Four directions together build a vJoy POV angle in `compute_outputs`, where two neighbors pressed together give a diagonal.

## Two loops that look alike

Both programs run the same kind of loop, about 500 times a second (`clock.tick(500)`):

```mermaid
flowchart LR
    subgraph loop["Every pass, ~2 ms"]
        direction LR
        E1["handle events<br/>(devices plugged in or out,<br/>mouse, keys, tray clicks)"]
        E2["inputs.poll()<br/>read the SpaceNavigator"]
        E3["compute_outputs()<br/>compute_xbox()"]
        E4["out.write()<br/>xout.write()"]
        E5["editor only:<br/>draw a frame<br/>(at most 60 per second)"]
        E1 --> E2 --> E3 --> E4 --> E5
    end
    E5 -. next pass .-> E1
```

- Reading and writing run at the full rate, so the game gets low latency.
- The editor only **draws** every `DRAW_INTERVAL` (1/60 s), because drawing is the slow part.
- `VJoyOutput.write` and `XboxOutput.write` only send values that **changed** since the last pass (`self.last`), so the high rate costs little.

## Where to go next

- What exactly is in the config file → [The configuration file](02-config-format.md)
- The math and the device classes → [mapper_core.py](03-core.md)
- The editor's drawing and clicking → [mapper_ui.py](04-editor.md)
