# 5. mapper_run.py – Play mode

Play mode is what you run while gaming. It has **no window**: it loads `mapper_config.json`, runs the same engine as the editor, and shows a **tray icon** with a menu. It is much shorter than the editor (about 330 lines), so it is a good second file to read.

## What `main()` does

```mermaid
flowchart TD
    A([start]) --> M{"already_running()?<br/>named mutex 'JoystickMapper.Play'"}
    M -- yes --> MSG["message box: already running"] --> X([exit])
    M -- no --> AR["autostart_refresh()<br/>fix the 'Start with Windows' entry if it points elsewhere"]
    AR --> C{"config file exists?"}
    C -- no --> MSG2["message box: save a mapping first"] --> X
    C -- yes --> INIT["pygame.init · load_config<br/>Inputs · VJoyOutput · XboxOutput"]
    INIT --> T["Tray() — starts its own thread<br/>(skipped if pystray / Pillow are missing)"]
    T --> LOOP

    subgraph LOOP["main loop, clock.tick(500)"]
        direction TB
        L1["pygame events → devices changed?"] --> L2["inputs.poll()<br/>out.write(compute_outputs())<br/>xout.write(compute_xbox())"]
        L2 --> L3["handle queued tray actions<br/>quit · pause · reload · editor"]
        L3 --> L4["editor closed? → reload, output on again"]
        L4 --> L5["once a second:<br/>status lines for the tray<br/>notify on new errors<br/>config file changed? → reload()"]
        L5 --> L1
    end

    LOOP -- "Quit or Ctrl+C" --> FIN["finally:<br/>out.close() · xout.close() — releases vJoy, unplugs pads<br/>tray.stop()"]
```

## Two threads, one queue

`pystray` runs the tray icon in its **own thread** (`icon.run_detached()`). The menu callbacks run in that thread, but vJoy, pygame and the config belong to the main loop. So the tray never does the work itself. It only **puts a word in a queue**, and the main loop picks it up:

```mermaid
sequenceDiagram
    participant U as You
    participant T as tray thread (pystray)
    participant Q as tray.actions (SimpleQueue)
    participant M as main loop

    U->>T: click "Pause output"
    T->>Q: put("pause")
    loop every pass
        M->>Q: empty()? get()
    end
    Q-->>M: "pause"
    M->>M: tray.paused = True<br/>set_output(False) → out/xout.set_enabled(False)
    M->>T: tray.set_state(lines, active) — icon turns gray, menu updates
```

The one exception is **Start with Windows**. It only writes a registry value, so `_toggle_autostart` does it right in the tray thread.

## Handing over to the editor

vJoy devices can only be fed by **one** program at a time. When you choose **Open editor**:

```mermaid
sequenceDiagram
    participant P as Play (main loop)
    participant E as Editor process
    participant F as mapper_config.json

    P->>P: set_output(False) — release vJoy and the Xbox pads
    P->>E: subprocess.Popen([python, mapper_ui.py])
    Note over E: the editor opens with Output ON:<br/>it now feeds vJoy itself
    E->>F: Save (any number of times)
    Note over P: still reloads the config when the file changes
    E-->>P: process ends (editor closed)
    P->>F: reload()
    P->>P: set_output(not paused) — Play feeds vJoy again
```

While the editor is open, the tray's Pause and Open editor items are grayed out (`tray.editor_open`).

## Reloading the config

Play mode never writes the config. It notices changes by the file's **modification time** (`os.path.getmtime`), checked once a second, and calls `reload()`: `load_config` plus `inputs.set_config(cfg)`. So you can also edit `mapper_config.json` in a text editor while playing. If the file is broken JSON, the error is printed and the old config keeps running.

## Start with Windows

The autostart entry is a value in `HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run`. The command is built by `autostart_command()`:

```
"C:\Windows\System32\conhost.exe" --headless "<python.exe>" "<folder>\mapper_run.py"
```

`conhost --headless` gives `python.exe` a hidden console. Why not `pythonw.exe`, which has no console at all? **HidHide** lets you allow certain programs to still see hidden devices, and it treats `pythonw.exe` as a different program from `python.exe`. Using `python.exe` everywhere means one HidHide entry is enough. The same reasoning is in `start_editor.bat` and in the installer's shortcuts.

`autostart_refresh()` runs at every start. If the entry exists but points to an old folder or another Python, it is rewritten to point here.

## Useful bits to reuse

- `message_box(text)`: a Windows message box via `ctypes`, also printed to the console.
- `summary(cfg, inputs, out)`: prints the connected devices and what each output has mapped.
- `python mapper_run.py --no-tray`: console only, handy for debugging, together with `play.bat`, which keeps the console open.
- `--config other.json`: run a different mapping file.
