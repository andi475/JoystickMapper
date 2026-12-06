"""Draws the arrow icons in axis_icons/ (the 3D arrows the editor can show next to output axes).
Run:  python make_axis_icons.py   - rewrites only the files below; your own icons in the folder stay.

The editor shows every picture in axis_icons/ (PNG, SVG, JPG, BMP, GIF, WEBP), named after the file."""
import math
import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame

HERE = os.path.dirname(os.path.abspath(__file__))
FOLDER = os.path.join(HERE, "axis_icons")
COLOR = (206, 206, 211)  # the editor's accent gray
# file name (without .png) -> motion drawn
ICONS = {"Yaw": "yaw", "Pitch": "pitch", "Roll": "roll", "Strafe left-right": "lateral",
         "Strafe up-down": "vertical", "Forward thrust": "thrust", "Forward-back": "forward"}


def render(motion, color=COLOR, size=(28, 20)):
    """A tiny 3D arrow for a motion, rendered as a shaded ribbon: a curved band around the axis the
    ship turns about (yaw, pitch, roll) or a flat, slightly thick arrow for sliding (strafe, forward/back),
    with wide arrowheads at both ends ('thrust': forward only). Lit from the upper left."""
    k = 4  # drawn 4x larger, then scaled down smoothly
    W, H = size[0] * k, size[1] * k
    big = pygame.Surface((W, H), pygame.SRCALPHA)
    # model space: x right, y up, z towards the viewer; about 2 units across
    # the ship's nose (+x) points into the screen and a bit to the right, its top up (+y)
    tilt = {"yaw": 0.6, "pitch": 0.3, "roll": 0.3, "lateral": 0.55, "vertical": 0.2}.get(motion, 0.6)
    turn = 0.55 if motion == "pitch" else 1.1  # pitch's ring would be seen edge-on
    ct, st, cu, su = math.cos(tilt), math.sin(tilt), math.cos(turn), math.sin(turn)
    light = (-0.45, 0.65, 0.6)

    def view(p):  # turn about the vertical axis, then tip the top towards the viewer
        x, y, z = p
        x, z = x * cu + z * su, -x * su + z * cu
        return (x, y * ct - z * st, y * st + z * ct)  # seen a little from above

    def proj(p):
        f = 5 / (5 - p[2])  # a little perspective
        return (W / 2 + p[0] * f * H * 0.47, H / 2 - p[1] * f * H * 0.47)

    def add(a, b, s=1.0):
        return (a[0] + b[0] * s, a[1] + b[1] * s, a[2] + b[2] * s)

    def shade(n, dim=1.0):
        ln = math.sqrt(sum(c * c for c in n)) or 1
        lit = abs(sum(a * b for a, b in zip(n, light))) / ln  # both sides of the band can be seen
        b = (0.5 + 0.5 * lit) * dim
        return tuple(min(255, int(c * b)) for c in color[:3])

    faces = []  # (depth, screen polygon, color)

    def ribbon(samples, thick=0.0):
        """samples: (centre, direction, side, half width) along the arrow, in model space."""
        vs = [(view(c), view(d), view(s), hw) for c, d, s, hw in samples]
        for (c0, d0, s0, w0), (c1, d1, s1, w1) in zip(vs, vs[1:]):
            n = (d0[1] * s0[2] - d0[2] * s0[1], d0[2] * s0[0] - d0[0] * s0[2], d0[0] * s0[1] - d0[1] * s0[0])
            if n[2] < 0:
                n = (-n[0], -n[1], -n[2])  # the normal that faces the viewer
            quad = [add(c0, s0, w0), add(c1, s1, w1), add(c1, s1, -w1), add(c0, s0, -w0)]
            depth = (c0[2] + c1[2]) / 2
            if thick:  # a slab: the far face (darker) and the two side walls
                back = [add(q, n, -thick) for q in quad]
                faces.append((depth - thick, back, shade(n, 0.45)))
                for a, b in ((0, 1), (3, 2)):
                    wall = [quad[a], quad[b], back[b], back[a]]
                    faces.append((depth - thick / 2, wall, shade(s0 if a == 0 else (-s0[0], -s0[1], -s0[2]), 0.7)))
            faces.append((depth, quad, shade(n)))

    def arrow_samples(point, steps, start, end, heads, shaft=0.17, head=0.38, head_len=0.42):
        """Samples along a path from start to end (path length units), shaft width, arrowheads at the ends."""
        out = []
        if heads[0]:
            for i in range(7):
                t = start + head_len * i / 6
                out.append((*point(t), head * i / 6))
        a = start + (head_len if heads[0] else 0)
        b = end - (head_len if heads[1] else 0)
        if heads[0]:
            out.append((*point(a), shaft))
        for i in range(steps + 1):
            out.append((*point(a + (b - a) * i / steps), shaft))
        if heads[1]:
            for i in range(7):
                t = b + head_len * i / 6
                out.append((*point(t), head * (6 - i) / 6))
        return out

    if motion in ("yaw", "pitch", "roll"):
        axis, u, v, a0, a1 = {
            # yaw and pitch: the front half of the ring, where the nose swings; roll: about the nose axis
            "yaw": ((0, 1, 0), (1, 0, 0), (0, 0, 1), -1.75, 1.75),
            "pitch": ((0, 0, 1), (1, 0, 0), (0, 1, 0), -1.75, 1.75),
            "roll": ((1, 0, 0), (0, 1, 0), (0, 0, 1), -math.pi + 0.75, math.pi - 0.75)}[motion]
        R = 0.8
        shift = (0, 0, 0) if motion == "roll" else (-0.4, 0, 0)  # centre the half ring in the icon

        def point(s):  # s: length along the ring
            th = s / R
            c, sn = math.cos(th), math.sin(th)
            centre = tuple(R * (c * u[i] + sn * v[i]) + shift[i] for i in range(3))
            d = tuple(-sn * u[i] + c * v[i] for i in range(3))
            return centre, d, tuple(c * u[i] + sn * v[i] for i in range(3))  # flat ring: wide outwards

        ribbon(arrow_samples(point, 40, a0 * R, a1 * R, (True, True), shaft=0.15, head=0.34, head_len=0.5),
               thick=0.12)
    else:
        a, b, side = {"lateral": ((0, 0, 1.1), (0, 0, -1.1), (1, 0, 0)),  # into the screen
                      "vertical": ((0, -0.95, 0), (0, 0.95, 0), (0, 0, 1))}.get(
            motion, ((-1.1, 0, 0), (1.1, 0, 0), (0, 0, 1)))  # forward / thrust: to the right
        L = math.dist(a, b)
        d = tuple((b[i] - a[i]) / L for i in range(3))

        def point(s):
            return add(a, d, s), d, side

        ribbon(arrow_samples(point, 4, 0, L, (motion != "thrust", True), shaft=0.22, head=0.5, head_len=0.6),
               thick=0.14)
    for _, poly, col in sorted(faces, key=lambda f: f[0]):  # far faces first
        pts = [proj(p) for p in poly]
        pygame.draw.polygon(big, col, pts)
        pygame.draw.polygon(big, col, pts, 1)  # closes hairline gaps between neighbouring faces
    return big  # 4x the display size: the editor scales it down smoothly


def main():
    os.makedirs(FOLDER, exist_ok=True)
    for name, motion in ICONS.items():
        path = os.path.join(FOLDER, name + ".png")
        pygame.image.save(render(motion), path)
        print("wrote", path)


if __name__ == "__main__":
    main()
