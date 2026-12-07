# 4. mapper_ui.py – the editor

The editor is one class, `App`, plus some drawing helpers at the top of the file. It uses **pygame** for everything: there is no GUI toolkit with widgets. Every button, bar and menu is drawn by hand. That sounds like a lot, but it follows one simple pattern, and once you have seen it, the whole file reads the same way.

## The big idea: immediate-mode drawing

Most GUI toolkits keep a tree of widget objects. This editor keeps **none**. Every frame (up to 60 per second) it:

1. **clears the screen** and draws everything again from the current state (`self.cfg`, `self.focus`, `self.selected` …),
2. while drawing a clickable thing, **writes down** its rectangle and what a click on it should do, in the list `self.hits` (right-click: `self.rhits`),
3. after drawing, **checks the clicks** that happened since the last frame against that list.

```mermaid
sequenceDiagram
    autonumber
    participant SDL as pygame events
    participant Run as App.run()
    participant Draw as App.draw_frame()
    participant Hits as self.hits
    participant Act as an action, e.g. add_axis()

    SDL->>Run: MOUSEBUTTONDOWN at (x, y)
    Run->>Run: clicks.append((x, y)) — just remembered
    Note over Run: … read inputs, compute and write outputs …
    Run->>Draw: draw_frame(now)
    Draw->>Hits: hits = [] (start fresh)
    loop for every button / row drawn
        Draw->>Hits: append((rect, callback))
    end
    Run->>Hits: for each click: search hits from the END
    Hits-->>Run: first rect that contains the click
    Run->>Act: callback()
    Act->>Act: changes self.cfg / self.focus … sets dirty
    Note over Run,Draw: the next frame draws the new state
```

Why search from the end? What is drawn **later** lies **on top**. An open menu is drawn last, so its items win over the buttons under it. Overlays use this to be modal: the first thing they add is a hit covering the whole window that does nothing (or closes the menu), so clicks never reach what is behind them.

A button in this style is just a function call:

```python
self.button(pygame.Rect(x, y, 70, 22), "Remove", lambda i=i: self.remove("axes", key, i), clip=area)
```

`App.button` draws the background and label, lightens it when the mouse is over it (`hover`), and adds `(rect, callback)` to `self.hits`. `App.click_area` does the same without drawing anything, for things like a whole row.

> **The `lambda i=i:` trick.** Callbacks are created inside loops. Python closures look up variables when they *run*, not when they are created, so `lambda: self.remove(i)` in a loop would remove the *last* `i` every time. Writing `lambda i=i:` saves the current value. You will see this pattern everywhere.

## The screen and who draws what

```
┌──────────────────────────┬─────────────────────────────────────────────────────────────────┐
│ draw_inputs()            │ draw_outputs():  [vJoy 1][vJoy 2][Xbox 1][+]       [Output: ON] │
│                          │ status line                                    [vJoy 1: enabled]│
│ T.16000M  [Map all …]    ├───────────────────────────┐   ┌─────────────────────────────────┤
│  Axis 1 cal ▕▕▕▕▕|  +0.01│ draw_vjoy_overview()      │   │ draw_selected_panel()           │
│  Axis 2     ▕▕▕▕▕|  +0.00│   or draw_xbox_overview() │   │  (only for a selected button)   │
│  [1][2][3][4]…[1↑][1→]   │                           │   │ draw_details()                  │
│                          │ AXES                      │   │  VJOY 1 - X AXIS  ☐ Show w/ ctr │
│ TWCS Throttle            │  X  ↻ ▕▕▕▕|▕▕▕  +0.00 ×2  ├───┤  X ▕▕▕▕▕|▕▕▕▕▕ +0.00          │
│  Axis 1 …                │  Y    …         overview_ │   │  + T.16000M - Axis 1  [Remove]  │
│                          │                    row()  │   │   [Invert][∕ Curve: Soft ▸][DZ] │
│ SpaceNavigator           │ BUTTONS                   │   │   curve_editor() when open      │
│  X …                     │  [1][2][3]… button_cell() │   │  + SpaceNavigator - RZ …        │
│                          │                           │   │                                 │
│                          ├───────────────────────────┘   └─────────────────────────────────┤
│                          │ draw_bottom():  [Save] [Import…] [Export…]   status text        │
└──────────────────────────┴─────────────────────────────────────────────────────────────────┘
  left_w()                   columns() → mid_x, mid_w       COL_GAP   right_x, right_w
```

- **Left column**: every connected device, its axes as rows and its buttons and hat directions as small cells. Click one to **select** it (blue).
- **Middle column**: the **overview** of the output on the current tab. One row per axis, a grid of cells for buttons and POV directions. Click one to **focus** it.
- **Right column**: the **details** of the focused output. Its live value, and every input mapped to it with that input's settings.
- The shape that joins the focused overview row to the details (the dark background in the `COL_GAP`) is drawn by `draw_focus_link` (see [the focus shape](#the-focus-shape)).

The widths come from `left_w()` and `columns()`. The window can't get smaller than `MIN_W × MIN_H` (1140 × 640), the size where everything still fits.

### The draw calls, as a tree

```mermaid
flowchart TD
    F["draw_frame(now)"] --> BG["fill BG + faint logo<br/>logo_outline()"]
    F --> I["draw_inputs(now)<br/><i>left column</i>"]
    F --> O["draw_outputs(now)<br/><i>tabs, status, then:</i>"]
    O --> OV["draw_vjoy_overview / draw_xbox_overview<br/><i>middle column</i>"]
    OV --> OR["overview_row() per axis"]
    OV --> BC["button_cell() per button / POV direction"]
    O --> D["draw_details()<br/><i>right column</i>"]
    D --> SP["draw_selected_panel()"]
    D --> ROW["output_row() — the output itself"]
    D --> ASR["axis_source_rows() per mapped axis input"]
    ASR --> CE["curve_editor() if open"]
    O --> FL["draw_focus_link()"]
    O --> BOT["draw_bottom() — Save, Import, Export, status"]
    F --> GL["apply_glow()<br/><i>all glows at once</i>"]
    F --> OVL["draw_overlay()"]
    OVL --> CAL["draw_calibration()"]
    OVL --> MENU["draw_menu()"]
    OVL --> Q["draw_quit_dialog()"]
```

## The state – what `App` remembers

Everything on screen is computed from these attributes (set in `App.__init__`):

| Attribute | Example | Meaning |
|---|---|---|
| `cfg` | dict | The whole configuration, edited in place. See [the config page](02-config-format.md). |
| `dirty` | `True` | Changed since the last save. Set by `changed(msg)`. |
| `status` | `"Curve: Soft  (not saved yet)"` | Text at the bottom |
| `kind`, `vid` | `"vjoy"`, `1` | Which output tab is shown. Change with `set_vid(vid, kind)`. |
| `selected` | source dict or `None` | The input clicked on the left |
| `focus` | `("axes", "x")`, `("buttons", "5")`, `("povs", "1-up")`, `None` | The output shown in the details. Change with `set_focus`, or `toggle_focus` for a click on the same one again. |
| `btn_target` | `5` | vJoy button number for **Map** in the selected-button panel |
| `curve_open` | source dict or `None` | Whose curve editor is open. Compared with `is`: the exact dict in `cfg`. |
| `drag` | function or `None` | Called with the mouse position every pass while the left button is held |
| `menu` | dict or `None` | The open context menu, see [overlays](#overlays-menus-and-dialogs) |
| `calib` | dict or `None` | The open calibration dialog's state |
| `quit_dialog` | bool | The "Unsaved changes" dialog is open |
| `scroll`, `max_scroll` | `{"l": 0, "m": 120, "r": 0}` | Scroll offset of each column, in pixels |
| `track`, `last_key` | | When each input last moved (for the glow and the "white while moving" bars) |
| `inputs`, `out`, `xout` | | The engine objects from `mapper_core` |
| `outputs`, `xbox_outputs` | | This pass's results of `compute_outputs` / `compute_xbox`, used for the live bars |
| `hits`, `rhits` | lists | Click targets of the current frame |

Attributes starting with `_` (`_focus_rect`, `_details_box`, `_link_poly`, `_curve_graph`, `_text_cache` …) are scratch values that one drawing step leaves for a later one.

## From a click to a mapping

The core workflow, select an input and then add it to an output, touches these methods:

```mermaid
sequenceDiagram
    actor You
    participant L as left column
    participant App
    participant M as middle column
    participant R as right column

    You->>L: click "Axis 1"
    L->>App: toggle_select(src)
    App->>App: select(src): selected = src<br/>focus = first_output_with(src)
    Note over M: rows that accept an axis get a blue "+ Add"
    You->>M: click "+ Add" on row Y
    M->>App: add_axis("y") then set_focus(("axes", "y"))
    App->>App: cfg["vjoy"]["1"]["axes"]["y"].append(new source)<br/>changed("… -> vJoy 1 Y")
    Note over R: details now show Y with the new input
    You->>R: click "Invert"
    R->>App: toggle_invert(src) — edits that source dict in place
    You->>App: click "Save"
    App->>App: save() → save_config(cfg)
```

The "add" methods all look alike: `add_axis`, `add_button` (vJoy button `btn_target`), `add_pov_dir`, `add_xbox_button`. Each builds a **new** source dict from `self.selected` (copying only `dev`, `kind`, `index`, `dir`), refuses duplicates with `input_key`, appends it, focuses the output, and calls `changed(...)`.

The setting buttons change the source dict **in place**: `toggle_invert`, `cycle_deadzone`, `set_curve_preset`, `set_range`, `set_out_half`. Because the dict *is* the one in `self.cfg`, the change is live immediately. This loop computes outputs from `self.cfg` again in the next pass.

## Drawing helpers

At the top of the file (module functions), shared by everything:

| Helper | Draws |
|---|---|
| `chamfer(surf, color, rect, width=0)` | The UI's basic shape: a rectangle with the top-left and bottom-right corners cut. `width=1` gives just the outline. |
| `draw_bar(surf, rect, v, color)` | A segmented bar for −1..1, filled from the middle |
| `draw_bar01(...)` | The same for 0..1, filled from the left |
| `draw_axis_bar(..., trigger, centered)` | Picks one of the two |
| `add_glow(surf, rect, color, strength)` | **Queues** a soft glow. `apply_glow` adds all glows at the end of the frame, on top of everything. |
| `aa_lines(size, pts, color, width)` | A smooth (antialiased) polyline: drawn 6× larger, scaled down, cached |
| `aa_disc(surf, pos, radius, color, edge, edge_w)` | A smooth dot, placed with quarter-pixel precision, cached |
| `curve_glyph(surf, rect, src, color)` | The tiny curve picture on the Curve button |
| `axis_icon(name)`, `blit_icon(...)` | Pictures from `axis_icons/`, fitted to 28 × 20 and cached |
| `logo_outline(size)` | The faint logo in the corner, traced from the shapes in `Icon.svg` |

And as `App` methods: `text(s, pos, font, color, max_w)` (cuts text with "..." to fit `max_w`), `rendered(font, s, color)` (cached text surfaces), `button`, `click_area`, `hover`, `section` (a heading in capitals).

### Caches

Drawing everything 60 times a second is only fast because the slow parts are cached:

| Cache | Key | What is slow without it |
|---|---|---|
| `_text_cache` | font, text, color | `font.render` |
| `_fit_cache` | font, text, width | shortening text to fit |
| `_GLOW_CACHE` | size, color | the blurred glow sprite |
| `_AA_LINES`, `_AA_DISCS` | points / radius, color | 6× drawing + smoothscale |
| `_ICON_CACHE`, `_LOGO` | name / size | loading and scaling pictures |

Each cache clears itself when it gets large. If you add a drawing helper that is slow, give it a cache the same way.

## Clipping and scrolling

Each column draws into its own area and can scroll. The pattern (see `draw_vjoy_overview`):

```python
area = self.overview_area(x0, w, y)          # the visible rectangle of the column
self.screen.set_clip(area)                   # drawing outside it is cut off
yy = y + 4 - self.scroll["m"]                # start higher when scrolled
...draw rows, yy grows...
self.finish_scroll("m", yy, area)            # remember how far it can scroll; set_clip(None)
```

Buttons get `clip=area`, so their *click* rectangle is cut too. A button scrolled half out of view can only be clicked on its visible part. The mouse wheel changes `scroll["l" | "m" | "r"]` for the column under the mouse (in `run`).

## Overlays: menus and dialogs

Drawn last by `draw_overlay`, so they are on top and their hits win.

**Context menus** are a small dict:

```python
self.menu = {
    "pos": (x, y),                       # where it opens
    "title": "vJoy 1",                   # optional gray first line
    "items": [                           # (label, callback, enabled[, icon name])
        ("Open", lambda: self.set_vid(1, "vjoy"), True),
        ("Delete configuration (12)...", lambda: ..., True),
    ],
    "current": "Yaw",                    # optional: this label is highlighted
}
```

`draw_menu` closes the menu before calling an item's callback, and any click outside closes it too. `confirm(pos, question, fn)` is just a menu with **Delete** / **Cancel**, used before anything destructive.

| Opened by | Method | Right-click on |
|---|---|---|
| `open_axis_menu` | Select, Calibrate…, Reset calibration | an axis row on the left |
| `open_input_menu` | Delete configuration | a device title on the left |
| `open_output_menu` | Open, Enable/Disable, Delete configuration | a tab |
| `open_icon_menu` | the icon files, No icon, Open icon folder… | the icon spot of an overview row |

**Dialogs** (`draw_calibration`, `draw_quit_dialog`) darken the window, add a full-window hit that does nothing (modal), and draw their own buttons.

## Dragging

pygame gives only "button down", "moved" and "button up". The editor keeps it simple:

1. A click on the curve graph runs `curve_press`, which sets `self.drag = lambda pos: self.curve_drag(src, i, pos)`.
2. Every pass of `run`, while the left button is held, `self.drag(mouse position)` is called.
3. `MOUSEBUTTONUP` (or the button not being held any more) sets `self.drag = None`.

Any other draggable thing can use the same attribute.

## The focus shape

The dark shape joining the focused overview row and the details column is a polygon built from three rectangles:

- `_focus_rect`: the focused row or cell, recorded by `overview_row` / `button_cell`
- `_details_box`: the top and bottom of what the details column drew, recorded by `draw_details`
- the gap between the columns

`draw_focus_link` builds the outline, and `bevel()` cuts its corners. The catch: the shape's **background** must be drawn *before* the columns, but it is only known *after* them. So the polygon is saved in `_link_poly` and filled at the start of the next frame. When it changed, `draw_frame` simply draws the frame a second time at once (`_link_changed`), so you never see it lag behind.

## The curve editor

`axis_source_rows` draws one mapped axis input. If `curve_open is src`, it calls `curve_editor`:

```mermaid
flowchart LR
    subgraph ed["curve_editor(src, …)"]
        G["graph g (square)<br/>grid · 1:1 diagonal · curve (aa_lines)<br/>green 'sent' line if In/Out ≠ full<br/>live dot from inputs.curve_input()"]
        P["presets column<br/>PRESET_CURVES + Custom<br/>Mirror check box"]
        RNG["Input / Output rows<br/>set_range / set_out_half"]
    end
    G -- "left click → curve_press<br/>(converts to points, grabs or adds one)" --> DR["self.drag = curve_drag"]
    G -- "right click → curve_remove" --> RM["point removed"]
```

- `curve_to_graph` / `graph_to_curve` convert between curve values (−1..1) and screen pixels.
- `custom_curve(src)` turns a preset (or an imported Bézier) into editable points with `curve_points()`. It turns `mirror` on if the curve is the same both ways.
- `curve_drag` keeps the points sorted. The ends can only move up and down, and with Mirror on the point opposite moves too.
- The height the editor needs is computed separately (`curve_editor_height`), because the blue frame around the selected input is drawn *before* its content (so its glow is behind it).

## Colors and sizes

All colors are constants near the top: `BG`, `PANEL`, `ROW`, `BUTTON`, `TEXT`, `DIM`, `ACCENT` …, each with a comment saying where it is used. The theme is shades of gray. Only status gets color: **green** means really being sent, **red** means a problem, and **blue** means the selected input and everything that belongs to it.

Layout numbers are constants too: `ROW_H`, `SRC_GAP` (space between mapped inputs), `FRAME_PAD` (space inside the blue frame), `COL_GAP`, `MIN_W`, `MIN_H`, `DRAW_INTERVAL`.

## The main loop – `App.run`

```mermaid
flowchart TD
    S([start]) --> EV["pygame.event.get()<br/>QUIT → quit dialog if dirty<br/>device events → inputs.refresh()<br/>wheel → scroll · clicks → remembered<br/>button up → drag = None · Esc → close menu"]
    EV --> RD["inputs.poll()<br/>outputs = compute_outputs()<br/>out.write() · same for Xbox"]
    RD --> DG{"drag set and<br/>button held?"}
    DG -- yes --> DC["drag(mouse pos)"] --> T
    DG -- no --> T{"1/60 s since<br/>last draw?"}
    T -- no --> W
    T -- yes --> DF["draw_frame()"] --> CL["run remembered clicks<br/>against hits / rhits"] --> FL["display.flip()"] --> W["clock.tick(500)"]
    W --> EV
```

Clicks are handled **after** drawing, so the `hits` list matches what you see on screen.

## Error handling at start

The `try:` around the imports at the top catches missing packages. `fatal()` then shows a Windows message box and writes `mapper_error.log`. This matters because the Start Menu shortcut runs the editor without a visible console, so a plain traceback would just vanish.
