"""Import a Joystick Gremlin R13 profile (.xml): plain remaps of axes, buttons and hats,
including response curves. Macros, modes, conditions etc. are reported as skipped."""
import xml.etree.ElementTree as ET

from mapper_core import HAT_DIRS, VJOY_AXES, pov_key


def _close(p, q):
    return abs(p[0] - q[0]) < 1e-6 and abs(p[1] - q[1]) < 1e-6


def _curve(action_set):
    """Returns (invert, curve) for an action set's response curve."""
    rc = action_set.find("response-curve")
    mapping = rc.find("mapping") if rc is not None else None
    if mapping is None:
        return False, None
    pts = [(float(p.get("x")), float(p.get("y"))) for p in mapping.findall("control-point")]
    if len(pts) == 2:
        a, b = sorted(pts)
        if _close(a, (-1, 1)) and _close(b, (1, -1)):
            return True, None   # plain inversion
        if _close(a, (-1, -1)) and _close(b, (1, 1)):
            return False, None  # identity
    if mapping.get("type") == "cubic-bezier-spline":
        return False, {"type": "bezier", "points": [list(p) for p in pts]}
    return False, {"type": "linear", "points": [list(p) for p in sorted(pts)]}


def import_profile(path, cfg):
    """Replaces the mappings of every vJoy device used in the profile. Returns (count, skipped list)."""
    root = ET.parse(path).getroot()
    if root.tag != "profile":
        raise ValueError("this is not a Joystick Gremlin profile")
    imported, skipped, count = {}, [], 0

    for dev in root.iter("device"):
        if dev.get("type") != "joystick":
            continue
        name = dev.get("name")
        modes = dev.findall("mode")
        if not modes:
            continue
        mode = next((m for m in modes if m.get("name") == "Default"), modes[0])
        if len(modes) > 1:
            skipped.append(f"{name}: only mode '{mode.get('name')}' imported")
        # Gremlin numbers axes by HID usage (X=1 ... Dial=8); SDL numbers the existing axes 0,1,2...
        axis_ids = sorted(int(a.get("id")) for a in mode.findall("axis"))

        for tag in ("axis", "button", "hat"):
            for inp in mode.findall(tag):
                iid = int(inp.get("id"))
                for container in inp.findall("container"):
                    if container.get("type") != "basic":
                        skipped.append(f"{name} {tag} {iid}: container '{container.get('type')}'")
                        continue
                    for aset in container.findall("action-set"):
                        for child in aset:
                            if child.tag not in ("remap", "response-curve"):
                                skipped.append(f"{name} {tag} {iid}: action '{child.tag}'")
                        for r in aset.findall("remap"):
                            vid = r.get("vjoy")
                            out = imported.setdefault(vid, {"axes": {}, "buttons": {}, "povs": {}})
                            if tag == "axis" and r.get("axis") and r.get("axis-type", "absolute") == "absolute":
                                invert, curve = _curve(aset)
                                src = {"dev": name, "kind": "axis", "index": axis_ids.index(iid),
                                       "invert": invert, "deadzone": 0.0}
                                if curve:
                                    src["curve"] = curve
                                out["axes"].setdefault(VJOY_AXES[int(r.get("axis")) - 1], []).append(src)
                            elif tag == "button" and r.get("button"):
                                out["buttons"].setdefault(r.get("button"), []).append(
                                    {"dev": name, "kind": "button", "index": iid - 1})
                            elif tag == "hat" and r.get("hat"):
                                for d in HAT_DIRS:  # a hat is four buttons: one mapping per direction
                                    out["povs"].setdefault(pov_key(r.get("hat"), d), []).append(
                                        {"dev": name, "kind": "hatdir", "index": iid - 1, "dir": d})
                            else:
                                skipped.append(f"{name} {tag} {iid}: unsupported remap {dict(r.attrib)}")
                                continue
                            count += 1

    for vid, out in imported.items():
        cfg["vjoy"][str(vid)] = out
    return count, skipped
