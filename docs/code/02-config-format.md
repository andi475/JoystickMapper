# 2. The configuration file

Everything you set up in the editor is stored in **`mapper_config.json`**, next to the code. It is plain JSON, so you can open it in any editor. Git ignores it (`.gitignore`), because it is your personal mapping.

- **Written by:** `save_config()` in `mapper_core.py`, called by the editor's **Save** and **Export…**. It writes to `mapper_config.json.tmp` first and then renames it, so a crash never leaves half a file.
- **Read by:** `load_config()`, used by the editor at start and on **Import…** of a `.json`, and by Play mode at start and whenever the file's modification time changes.

## The shape of the file

```mermaid
classDiagram
    direction LR
    class Config {
        version : 3
        spacenav : SpaceNav settings
        calibration : device - axis - Calibration
        vjoy : vJoy id - Output
        xbox : pad number - Output
        icons : editor only
        uncentered : editor only
    }
    class SpaceNav {
        max_raw : 350
        deadzone : 15
    }
    class Output {
        axes : axis name - list of Source
        buttons : button name - list of Source
        povs : n-dir - list of Source
        disabled : true, optional
    }
    class Source {
        dev : device id
        kind : axis, button or hatdir
        index : number from 0
        dir : hat direction, hatdir only
        invert, deadzone, curve : axis only
        range, out_half : axis only
    }
    class Calibration {
        min : number
        max : number
        center : number, optional
    }
    Config --> SpaceNav
    Config --> "0..16" Output : vjoy
    Config --> "0..4" Output : xbox
    Output --> "*" Source
    Config --> "*" Calibration
```

## A complete small example

```jsonc
{
  "version": 3,
  "spacenav": { "max_raw": 350, "deadzone": 15 },     // SpaceNavigator: full deflection, raw noise floor

  "calibration": {                                    // per device id, per axis index (as a string)
    "T.16000M": {
      "0": { "min": -0.98, "max": 0.99, "center": 0.01 },   // a stick: has a center
      "3": { "min": -1.0,  "max": 1.0 }                       // a slider: no center
    }
  },

  "vjoy": {
    "1": {                                            // vJoy device 1
      "axes": {
        "x": [                                        // vJoy axis X gets the SUM of these inputs
          { "dev": "T.16000M", "kind": "axis", "index": 0,
            "invert": false, "deadzone": 0.02, "curve": { "preset": "Soft" } },
          { "dev": "SpaceNavigator", "kind": "axis", "index": 5,
            "invert": true, "deadzone": 0.0 }
        ],
        "sl0": [
          { "dev": "TWCS Throttle", "kind": "axis", "index": 6, "invert": false, "deadzone": 0.0,
            "curve": { "type": "linear", "points": [[-1, -1], [0, -0.6], [1, 1]], "mirror": false },
            "range": "pos", "out_half": "pos" }
        ]
      },
      "buttons": {                                    // keys are vJoy button numbers, as strings
        "1": [ { "dev": "T.16000M", "kind": "button", "index": 0 } ],
        "2": [ { "dev": "T.16000M", "kind": "button", "index": 1 },
               { "dev": "TWCS Throttle", "kind": "button", "index": 4 } ]   // either one presses it
      },
      "povs": {                                       // "<POV number>-<direction>"
        "1-up":    [ { "dev": "T.16000M", "kind": "hatdir", "index": 0, "dir": "up" } ],
        "1-right": [ { "dev": "T.16000M", "kind": "hatdir", "index": 0, "dir": "right" } ]
      }
    },
    "2": { "axes": {}, "buttons": {}, "povs": {}, "disabled": true }   // kept, but nothing is sent
  },

  "xbox": {
    "1": {
      "axes":    { "lx": [ { "dev": "T.16000M", "kind": "axis", "index": 0, "invert": false, "deadzone": 0.0 } ],
                   "rt": [ { "dev": "TWCS Throttle", "kind": "axis", "index": 2, "invert": false,
                             "deadzone": 0.0, "range": "full" } ] },
      "buttons": { "A":  [ { "dev": "T.16000M", "kind": "button", "index": 0 } ],
                   "UP": [ { "dev": "T.16000M", "kind": "hatdir", "index": 0, "dir": "up" } ] },
      "povs": {}                                      // Xbox pads have no POVs: the D-pad is 4 buttons
    }
  },

  "icons":      { "vjoy": { "1": { "x": "Roll", "y": "Pitch" } } },   // editor only
  "uncentered": { "vjoy": { "1": ["sl0"] } }                          // editor only
}
```

(The real file is plain JSON without comments. The `//` notes above are only for reading.)

## Top-level keys

| Key | Type | Used by | Meaning |
|---|---|---|---|
| `version` | int | – | Always `3` now. Set by `hats_as_buttons()`. |
| `spacenav` | dict | core | `max_raw`: the raw value that counts as full deflection. `deadzone`: raw values below this read as 0. |
| `calibration` | dict | core | `{device id: {axis index as str: {"min", "max", "center"?}}}` in the device's own −1..1 units. Without `center` the axis is treated as a throttle or slider: a straight line from min to max. |
| `vjoy` | dict | core | `{vJoy id as str: Output}` |
| `xbox` | dict | core | `{pad number as str: Output}` |
| `icons` | dict | editor | `{"vjoy" or "xbox": {id: {axis: icon name}}}`: the picture next to an output axis. The name is a file name in `axis_icons/` without its extension. |
| `uncentered` | dict | editor | `{"vjoy" or "xbox": {id: [axis, …]}}`: output axes whose preview bar fills from the left instead of from the middle. Only changes the display. |

## An output

| Key | vJoy keys | Xbox keys |
|---|---|---|
| `axes` | `x y z rx ry rz sl0 sl1` (`VJOY_AXES`) | `lx ly rx ry lt rt` (`XBOX_AXES`) |
| `buttons` | `"1"` … `"128"` | `A B X Y LB RB LT RT BACK START LS RS GUIDE UP DOWN LEFT RIGHT` (`XBOX_BUTTONS`) |
| `povs` | `"1-up"` … `"4-left"` (`pov_key(n, dir)`) | always empty |
| `disabled` | optional `true`: mappings are kept but not sent | same |

Each value is a **list** of sources. An empty list, or a missing key, means "not mapped". The editor deletes a key when you remove its last source (`App.remove`).

## A mapping: the source dict

The same small dict is used for **"this input"** everywhere: as a mapping in the config, as `App.selected` in the editor, and as the argument to `Inputs.read(src)`.

| Field | Kinds | Values | Meaning |
|---|---|---|---|
| `dev` | all | `"T.16000M"`, `"SpaceNavigator"`, `"Joystick #2"` | Device id. It is the device's name, with ` #2`, ` #3` … if you have several of the same name (`Inputs.refresh`). |
| `kind` | all | `axis`, `button`, `hatdir` (`hat` only in old files) | What it is |
| `index` | all | int, counting from 0 | Which axis, button or hat of the device. The editor shows it counting from 1. |
| `dir` | `hatdir` | `up right down left` | Which hat direction |
| `invert` | axis | bool | Flip the sign (after the deadzone) |
| `deadzone` | axis | `0.0 0.02 0.05 0.10` (`DEADZONES`) | Part of the range around 0 that reads as 0 |
| `curve` | axis | see below | Response curve; missing means linear |
| `range` | axis | `"full"` (or missing), `"pos"`, `"neg"` | **Input** range: use only the + or − half of the input, stretched to −1..1 |
| `out_half` | axis | missing, `"pos"`, `"neg"` | **Output** range: squeeze −1..1 into 0..1 or 0..−1 |

The identity of an input is `input_key(src)` = `(dev, kind, index, dir)`. Two sources with the same key are "the same input", whatever their settings. The editor uses this to stop you mapping the same input twice to one output, and to color everything that belongs to the selected input blue.

### Curves

| Form | Example | How it is computed (`apply_curve`) |
|---|---|---|
| none | key missing | unchanged |
| preset | `{"preset": "Soft"}` | `sign(v) · abs(v) ^ exponent`, exponents in `PRESET_CURVES`. An unknown name works as Linear. |
| straight-line points | `{"type": "linear", "points": [[x, y], …], "mirror": true}` | Straight lines between the points (`_linear_eval`). `mirror` is only for the editor: dragging one point moves its mirror image too. |
| Bézier | `{"type": "bezier", "points": […]}` | Cubic Bézier segments (`_bezier_eval`). Only made by the Gremlin import. The editor turns it into points when you edit it. |

## Old files

`load_config` quietly upgrades two older formats:

1. **Whole hats** (`"povs": {"1": [{"kind": "hat", …}]}`) are split into four directions by `hats_as_buttons()`. On Xbox pads they become the `UP/RIGHT/DOWN/LEFT` buttons.
2. **Icons** in the first format (`{"1": {...}}` without the `"vjoy"` level) are moved under `"vjoy"`.

`load_config` copies only the top-level keys it knows, so an unknown **top-level** key disappears the next time the editor saves. Unknown keys **inside** an output or a source dict are kept, because those dicts are used as they are and never rebuilt.
