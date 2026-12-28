"""Draw a mesh to a PNG on the CPU: no GPU and no window needed."""
import numpy as np
from PIL import Image, ImageDraw

VIEWS = {"front": (0, 12), "corner": (35, 28), "side": (90, 12), "top": (0, 89)}


def render(mesh, path=None, view="corner", size=512, colours=None):
    """view is a name from VIEWS or (turn, tilt) in degrees.
    colours is one RGB row per face, or None for plain blue."""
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
    if colours is None:
        colours = np.tile([120, 165, 215], (len(mesh.faces), 1))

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
        img[y0:y1, x0:x1][draw] = colours[i] * shade[i]

    picture = Image.fromarray(img).resize((size, size), Image.LANCZOS)
    if path:
        picture.save(path)
    return picture


def sheet(meshes, path, view="corner", columns=4, size=300):
    """Put several named meshes in one labelled picture."""
    _page({n: render(m, view=view, size=size) for n, m in meshes.items()}, path, columns, size)


PALETTE = {"red": (225, 85, 75), "blue": (90, 140, 225), "green": (90, 185, 100),
           "orange": (245, 160, 60), "purple": (165, 105, 205), "cyan": (80, 195, 205),
           "pink": (240, 140, 185), "brown": (165, 120, 85), "yellow": (225, 205, 70)}


# For the vision model. No pure side view: there, things that stand side by side
# cover each other, and the model takes that for a mistake.
SHEET_VIEWS = {"front": (0, 12), "from the right": (35, 28), "from the left": (-35, 28), "top": (0, 89)}


def scene_sheet(meshes, path, cutaway=False, size=512):
    """Four views in one picture, one colour per object, for the vision model.
    With cutaway, one view has its front half removed to show the inside.
    Returns {object name: colour name}."""
    import trimesh
    names = {n: ("grey" if i == 0 else list(PALETTE)[(i - 1) % len(PALETTE)])
             for i, n in enumerate(meshes)}

    def combine(items):
        rgb = [np.tile(PALETTE.get(names[n], (200, 200, 200)), (len(m.faces), 1)) for n, m in items.items()]
        return trimesh.util.concatenate(list(items.values())), np.vstack(rgb)
    whole, rgb = combine(meshes)
    pictures = {n: render(whole, view=v, size=size, colours=rgb) for n, v in SHEET_VIEWS.items()}
    if cutaway:
        from checks import to_manifold, to_trimesh
        middle = float(whole.bounds[:, 1].mean())
        half = {n: to_trimesh(to_manifold(m).trim_by_plane([0, 1, 0], middle)) for n, m in meshes.items()}
        mesh, half_rgb = combine({n: m for n, m in half.items() if len(m.faces)})
        pictures.pop("from the left")
        pictures["cutaway (front half removed)"] = render(mesh, view="corner", size=size, colours=half_rgb)
    _page(pictures, path, 2, size)
    return names


def closeup(meshes, path, size=400):
    """One object, or several versions of it, large and from four sides. One row per version."""
    pictures = {}
    for name, mesh in meshes.items():
        for view, angle in {"front": (0, 12), "from the right": (35, 28), "from the left": (-35, 28), "back": (180, 12)}.items():
            pictures[f"{name}: {view}"] = render(mesh, view=angle, size=size)
    _page(pictures, path, 4, size)


def _page(pictures, path, columns, size):
    rows = -(-len(pictures) // columns)
    page = Image.new("RGB", (columns * size, rows * (size + 20)), "white")
    pen = ImageDraw.Draw(page)
    for i, (name, picture) in enumerate(pictures.items()):
        px, py = (i % columns) * size, (i // columns) * (size + 20)
        page.paste(picture, (px, py + 20))
        pen.text((px + 8, py + 5), name, fill="black")
    page.save(path)
