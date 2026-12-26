"""Shape library. Every function returns one solid that

* is centred on x = 0, y = 0 and stands on z = 0,
* has exactly the outside size it was asked for,
* faces the viewer, who looks along +y.
All lengths are millimetres.
"""
import math

from manifold3d import CrossSection, Manifold

from sandbox import solid_from_code

SEG = 48  # facets around a circle


# ---------- building blocks ----------

def _box(x, y, z, at=(0, 0, 0)):
    """Box centred in x and y, with its bottom at at[2]."""
    return Manifold.cube([x, y, z], True).translate([at[0], at[1], at[2] + z / 2])


def _cyl(d, h, at=(0, 0, 0), top=None):
    top = d if top is None else top
    return Manifold.cylinder(h, d / 2, top / 2, SEG).translate(list(at))


def _ball(at, rx, ry=None, rz=None):
    ry, rz = ry or rx, rz or rx
    return Manifold.sphere(1, SEG).scale([rx, ry, rz]).translate(list(at))


def _limb(*balls):
    """Smooth limb through a chain of (centre, radius) balls."""
    parts = [_ball(c, r) for c, r in balls]
    return _join([Manifold.batch_hull([a, b]) for a, b in zip(parts, parts[1:])])


def _join(parts):
    out = parts[0]
    for p in parts[1:]:
        out = out + p
    return out


def _fit(solid, width, depth, height):
    """Scale to an exact outside size, then centre it and stand it on z = 0."""
    x0, y0, z0, x1, y1, z1 = solid.bounding_box()
    solid = solid.translate([-(x0 + x1) / 2, -(y0 + y1) / 2, -z0])
    return solid.scale([width / (x1 - x0), depth / (y1 - y0), height / (z1 - z0)])


def _flat_bottom(solid, z=0):
    """Cut everything below z, so the object rests on a flat face."""
    return solid.trim_by_plane([0, 0, 1], z)


# ---------- basic solids ----------

def block(width, depth, height, hole=0):
    """Box, with an optional round hole of diameter `hole` from top to bottom."""
    solid = _box(width, depth, height)
    return solid - _cyl(hole, height + 2, (0, 0, -1)) if hole else solid


def cylinder(diameter, height):
    return _cyl(diameter, height)


def ball(diameter):
    return _fit(Manifold.sphere(1, 96), diameter, diameter, diameter)


def closed_box(width, depth, height, wall=1.6):
    """Sealed hollow box, for putting something inside."""
    return _box(width, depth, height) - _box(
        width - 2 * wall, depth - 2 * wall, height - 2 * wall, (0, 0, wall))


# ---------- furniture ----------

def round_table(diameter, height, top=4, leg=5):
    """Round top on four legs."""
    r = diameter * 0.32
    legs = [_cyl(leg, height - top + 1, (r * math.cos(a), r * math.sin(a), 0))
            for a in (math.pi / 4 + i * math.pi / 2 for i in range(4))]
    return _join([_cyl(diameter, top, (0, 0, height - top))] + legs)


def coffee_table(width, depth, height, top=3, leg=3):
    """Low rectangular table with four legs. Also works as a desk or dining table."""
    x, y = width / 2 - leg / 2 - 1, depth / 2 - leg / 2 - 1
    legs = [_box(leg, leg, height - top + 1, (sx * x, sy * y, 0))
            for sx in (-1, 1) for sy in (-1, 1)]
    return _join([_box(width, depth, top, (0, 0, height - top))] + legs)


def mug(diameter, height, wall=1.6):
    """`diameter` is the cup alone. The handle sticks out on +x."""
    ring, thick = height * 0.27, max(1.8, height * 0.11)
    handle = (CrossSection.circle(thick / 2, 24).translate([ring, 0]).revolve(SEG)
              .rotate([90, 0, 0]).translate([diameter / 2, 0, height * 0.5]))
    inside = _cyl(diameter - 2 * wall, height, (0, 0, wall))
    return _cyl(diameter, height) + handle - inside


def sofa(width, depth, height):
    """Complete with back, two arms and two seat cushions. The front faces -y."""
    arm, back, seat = width * 0.12, depth * 0.28, height * 0.5
    inner = width - 2 * arm
    parts = [_box(width, depth, height * 0.35),
             _box(width, back, height, (0, depth / 2 - back / 2, 0))]
    parts += [_box(arm, depth, height * 0.7, (s * (width - arm) / 2, 0, 0)) for s in (-1, 1)]
    gap = 0.8  # groove between the two cushions
    cushion = (inner - gap) / 2
    parts += [_box(cushion, depth - back, seat - 1,
                   (s * (cushion + gap) / 2, -back / 2, 1)) for s in (-1, 1)]
    return _join(parts)


def floor_lamp(diameter, height, pole=3):
    """Complete with foot, pole and shade."""
    shade = height * 0.28
    return _join([_cyl(diameter * 0.8, 2.5), _cyl(pole, height - 1),
                  _cyl(diameter, shade, (0, 0, height - shade), top=diameter * 0.6)])


def bookshelf(width, depth, height, shelves=4, board=1.8):
    """Complete with its shelves, open at the front (-y). `shelves` is the number
    of levels that can hold books."""
    space = (height - board * (shelves + 1)) / shelves
    solid = _box(width, depth, height)
    for i in range(shelves):
        solid = solid - _box(width - 2 * board, depth, space,
                             (0, -board, board + i * (space + board)))
    return solid


# ---------- structures ----------

def staircase(steps, width, rise, run, handrail="left", rail=2.5, rail_height=18):
    """Complete with all its steps and its handrail: never add those as separate
    objects. Climbs away from the viewer (+y). Left is the climber's left (-x).
    handrail is left, right, both or none. A handrail makes the total height
    larger than steps * rise."""
    length = steps * run
    solid = _join([_box(width, length - i * run, (i + 1) * rise, (0, i * run / 2, 0))
                   for i in range(steps)])
    if handrail not in ("left", "right", "both"):
        return solid
    for s in {"left": (-1,), "right": (1,), "both": (-1, 1)}[handrail]:
        x = s * (width / 2 - rail / 2)

        def top(i):
            return (x, -length / 2 + (i + 0.5) * run, (i + 1) * rise + rail_height)
        posts = sorted({0, steps // 3, 2 * steps // 3, steps - 1})
        solid = _join([solid, _limb((top(0), rail / 2), (top(steps - 1), rail / 2))]
                      + [_cyl(rail, rail_height + 1, (top(i)[0], top(i)[1], (i + 1) * rise - 1))
                         for i in posts])
    return solid


def gatehouse(width, depth, height):
    """Complete castle gatehouse: two round towers, a wall between them with an arch
    you can see through, and battlements on the wall and towers. Never add those as
    separate objects.
    A thin doorstep closes the arch at the bottom, so the opening is a
    measurable through-hole. The width must be at least 2.6 times the depth."""
    if width < 2.6 * depth:
        raise ValueError(f"a gatehouse {depth} deep must be at least {2.6 * depth:.0f} wide, to leave room for the arch")
    tower, merlon = depth, height * 0.09
    x = (width - tower) / 2
    wall_h, wall_d = height * 0.72, depth * 0.55
    wall = _box(2 * x, wall_d, wall_h)
    n = 5
    pitch = (2 * x - tower) / n
    wall = _join([wall] + [_box(pitch * 0.55, wall_d, merlon + 1,
                                ((i - (n - 1) / 2) * pitch, 0, wall_h - 1)) for i in range(n)])
    arch_w = (2 * x - tower) * 0.55
    spring, step = wall_h * 0.45, 1.5
    arch = (_box(arch_w, depth, spring - step, (0, 0, step))
            + _cyl(arch_w, depth, (0, 0, -depth / 2)).rotate([90, 0, 0]).translate([0, 0, spring]))
    parts = [wall - arch]
    for s in (-1, 1):
        body = _cyl(tower, height)
        cuts = [_box(tower * 1.2, tower * 0.2, merlon + 1, (0, 0, height - merlon))
                .rotate([0, 0, a]) for a in (0, 45, 90, 135)]
        well = _cyl(tower * 0.66, merlon + 1, (0, 0, height - merlon))
        parts.append((body - _join(cuts) - well).translate([s * x, 0, 0]))
    return _join(parts)


# ---------- organic shapes ----------

def cat(width, depth, height):
    """Sitting cat, facing the viewer."""
    parts = [
        Manifold.batch_hull([_ball((0, 3, 8), 10, 11, 9), _ball((0, -1, 23), 6.5, 6, 6)]),
        _ball((8, 8, 4), 5.5, 5.5, 5),                     # fills the gap behind the tail
        _ball((0, -3, 34), 8, 7, 7),                       # head
        _ball((0, -9, 32), 3.4, 2.8, 2.4),                 # muzzle
        _ball((0, -11.6, 33), 1.1),                        # nose
        _limb(((6, 13, 2.6), 2.6), ((13, 8, 2.6), 2.6), ((14, -2, 2.6), 2.5),
              ((9, -9, 2.6), 2.3)),                        # tail wrapped round
    ]
    for s in (-1, 1):
        ear = Manifold.batch_hull([_ball((s * 5, -2, 38), 3, 1.8, 2), _ball((s * 6.5, -2, 46), 0.8)])
        parts += [ear,
                  _ball((s * 8, 0, 6), 5, 8, 6),           # thigh
                  _limb(((s * 3.6, -6, 20), 3), ((s * 3.6, -9, 3), 2.5)),
                  _ball((s * 3.6, -11, 2), 2.8, 3.6, 2.3)]  # paw
    return _fit(_flat_bottom(_join(parts), 0.5), width, depth, height)


def rabbit(width, depth, height):
    """Crouching rabbit, seen from its side: head on -x, tail on +x."""
    parts = [
        _ball((3, 0, 10), 14, 9, 10),                      # body
        _ball((-10, 0, 17), 7.5, 6, 6.5),                  # head
        _ball((-16, 0, 15.5), 3, 3, 2.6),                  # nose
        _ball((17.5, 0, 9), 4),                            # tail
        _limb(((-8, 0, 12), 6), ((0, 0, 11), 8)),          # neck
    ]
    for s in (-1, 1):
        parts += [_ball((8, s * 6.5, 7), 7.5, 4.5, 7),     # thigh
                  _ball((3, s * 7.5, 2), 7, 2.8, 2.4),     # back foot
                  _limb(((-7, s * 4, 8), 3), ((-10, s * 4, 2), 2.2)),
                  Manifold.batch_hull([_ball((-7, s * 2.6, 21), 2), _ball((-3.5, s * 4, 30), 2.7, 1.7, 3),
                                       _ball((-1, s * 4.4, 37), 1.5, 1.2, 1.5)])]  # ear
    return _fit(_flat_bottom(_join(parts), 0.5), width, depth, height)


def mushroom(diameter, height):
    """One mushroom, stem and cap."""
    stem_h = height * 0.6
    cap = _flat_bottom(_ball((0, 0, 0), diameter / 2, diameter / 2, height - stem_h))
    solid = _cyl(diameter * 0.42, stem_h + 0.5, top=diameter * 0.32) + cap.translate([0, 0, stem_h])
    return _fit(solid, diameter, diameter, height)


def hollow_log(length, diameter, wall=3):
    """Lies along x and is open at both ends."""
    def along_x(d, l):
        return _cyl(d, l, (0, 0, -l / 2)).rotate([0, 90, 0])
    branch = _cyl(diameter * 0.26, diameter * 0.35, (0, 0, diameter / 2 - 1.5)).rotate([28, 0, 0])
    solid = (along_x(diameter, length) + branch.translate([length * 0.18, 0, 0])
             - along_x(diameter - 2 * wall, length + 2))
    return _flat_bottom(solid, -diameter / 2 + 0.8).translate([0, 0, diameter / 2 - 0.8])


def custom(width, depth, height, code=None):
    """Anything not in this list. A modeller agent writes the shape from "describe"."""
    if not code:
        return _box(width, depth, height)  # stands in until the shape is written
    return _fit(solid_from_code(code), width, depth, height)


ORGANIC = {"cat", "rabbit", "mushroom", "hollow_log"}
LIBRARY = {f.__name__: f for f in (
    block, cylinder, ball, closed_box, round_table, coffee_table, mug, sofa, floor_lamp, bookshelf,
    staircase, gatehouse, cat, rabbit, mushroom, hollow_log, custom)}


def is_organic(o):
    """Living or grown things have looser size and wall rules."""
    return o["shape"] in ORGANIC or (o["shape"] == "custom" and bool(o.get("organic")))


def build_shape(o):
    """Build one plan entry at the origin."""
    args = {k: int(v) if k in ("steps", "shelves") else v for k, v in o["args"].items()}
    if o["shape"] == "custom":
        args["code"] = o.get("code")
    return LIBRARY[o["shape"]](**args)
