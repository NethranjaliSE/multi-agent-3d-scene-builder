"""Draw a mesh to a PNG on the CPU: no GPU and no window needed."""
import numpy as np
from PIL import Image

VIEWS = {"front": (0, 12), "corner": (35, 28), "side": (90, 12), "top": (0, 89)}


def render(mesh, path=None, view="corner", size=512):
    """view is a name from VIEWS or (turn, tilt) in degrees."""
    turn, tilt = np.radians(VIEWS[view] if isinstance(view, str) else view)
    forward = np.array([-np.sin(turn) * np.cos(tilt), np.cos(turn) * np.cos(tilt), -np.sin(tilt)])
    right = np.array([np.cos(turn), np.sin(turn), 0.0])
    up = np.cross(right, forward)

    big = size * 2  # draw at double size, then shrink for smooth edges
    pts = mesh.vertices @ np.stack([right, up, forward]).T
    lo, hi = pts.min(0), pts.max(0)
    scale = big * 0.9 / max(hi[0] - lo[0], hi[1] - lo[1])
    x = (pts[:, 0] - (lo[0] + hi[0]) / 2) * scale + big / 2
    y = big / 2 - (pts[:, 1] - (lo[1] + hi[1]) / 2) * scale
    depth = pts[:, 2]

    light = -forward + 0.6 * up - 0.5 * right
    light /= np.linalg.norm(light)
    shade = 0.25 + 0.75 * np.clip(mesh.face_normals @ light, 0, 1)
    zbuf = np.full((big, big), np.inf)
    img = np.full((big, big, 3), 255, np.uint8)
    colour = np.array([120, 165, 215])

    for i in np.nonzero(mesh.face_normals @ forward < 0)[0]:  # faces toward us
        a, b, c = mesh.faces[i]
        xs, ys = x[[a, b, c]], y[[a, b, c]]
        x0, x1 = int(xs.min()), min(int(xs.max()) + 2, big)
        y0, y1 = int(ys.min()), min(int(ys.max()) + 2, big)
        area = (xs[1] - xs[0]) * (ys[2] - ys[0]) - (xs[2] - xs[0]) * (ys[1] - ys[0])
        if abs(area) < 1e-9:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
        w1 = ((gx - xs[0]) * (ys[2] - ys[0]) - (xs[2] - xs[0]) * (gy - ys[0])) / area
        w2 = ((xs[1] - xs[0]) * (gy - ys[0]) - (gx - xs[0]) * (ys[1] - ys[0])) / area
        z = depth[a] + w1 * (depth[b] - depth[a]) + w2 * (depth[c] - depth[a])
        old = zbuf[y0:y1, x0:x1]
        draw = (w1 >= -1e-6) & (w2 >= -1e-6) & (w1 + w2 <= 1 + 1e-6) & (z < old)
        old[draw] = z[draw]
        img[y0:y1, x0:x1][draw] = colour * shade[i]

    picture = Image.fromarray(img).resize((size, size), Image.LANCZOS)
    if path:
        picture.save(path)
    return picture


def sheet(meshes, path, view="corner", columns=4, size=300):
    """Put several named meshes in one labelled picture."""
    from PIL import ImageDraw
    rows = -(-len(meshes) // columns)
    page = Image.new("RGB", (columns * size, rows * (size + 20)), "white")
    pen = ImageDraw.Draw(page)
    for i, (name, mesh) in enumerate(meshes.items()):
        px, py = (i % columns) * size, (i // columns) * (size + 20)
        page.paste(render(mesh, view=view, size=size), (px, py + 20))
        pen.text((px + 8, py + 5), name, fill="black")
    page.save(path)
