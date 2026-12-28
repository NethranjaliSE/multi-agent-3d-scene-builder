"""Reads every number in the prompt with plain code and compares it with the scene.

The planner used to decide which sizes were checked, so a size it forgot, or quietly
changed, was never noticed. Here code finds "60 mm across" itself, works out which object it
belongs to, sets it in the plan and has it measured. A number that code cannot place with
certainty is never guessed: it is listed in the report as not measured.
"""
import re

import shapes

EDIT = "\nThen the person asked for this change: "

NUMBERS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve".split())} | {"fifteen": 15, "twenty": 20}
WORDS = {"across": "across", "diameter": "across", "wide": "wide", "width": "wide", "high": "high", "tall": "high",
         "height": "high", "deep": "deep", "depth": "deep", "long": "long", "length": "long", "thick": "thick",
         "thickness": "thick"}
MORE = {"taller": ("high", 1), "higher": ("high", 1), "shorter": ("high", -1), "lower": ("high", -1),
        "wider": ("wide", 1), "narrower": ("wide", -1), "deeper": ("deep", 1), "longer": ("long", 1),
        "thicker": ("thick", 1), "thinner": ("thick", -1)}
DISTANCE = {"apart", "away", "from", "between", "gap", "gaps", "space", "spacing", "above", "below", "behind", "clear",
            "to", "left", "right", "off", "distance", "closer", "nearer", "further", "farther", "up", "down", "forward",
            "forwards", "back", "backwards", "bigger", "larger", "smaller"}
# Words that end a name such as "round table": "a 60 mm round table WITH a mug".
STOP = set("with on in of at and or that which who beside next to by near behind under over above below through from inside "
           "around between standing stands stand sitting sits sit fully enclosed holding leaning is are has have it its a an the "
           "each both all while but so for as into onto lying lies resting rests hanging attached facing made without plus "
           "surrounded covered placed stacked centred centered touching exactly about side sides".split())
FILLER = {"is", "are", "of", "measuring", "measures", "about", "exactly", "roughly", "approximately", "being", "that",
          "which", "sized", "size", "each", "both", "all", "(", ":", "only", "just", "stands", "standing", "must", "should", "be"}
ARTICLE = {"a", "an", "the", "one", "its", "single"} | set(NUMBERS)
GROUND = {"base", "plate", "platform", "board", "ground", "floor", "baseplate", "plinth", "slab"}
SOLID = {"cube", "ball", "sphere", "globe"}  # one number gives every side
HOLES = {"hole", "bore"}

N = r"\d+(?:\.\d+)?"
GROUP = re.compile(rf"({N})(?:\s*(?:mm|cm))?(?:\s*(?:x|by)\s*({N})(?:\s*(?:mm|cm))?)?(?:\s*(?:x|by)\s*({N}))?[\s-]*(mm|cm)\b")
TOKEN = re.compile(r"[a-z]+|\d+(?:\.\d+)?|§|[,.;:()]")


def singular(word):
    if word.endswith("ves") and len(word) > 4:
        return word[:-3] + "f"
    return word[:-1] if word.endswith("s") and not word.endswith("ss") and len(word) > 3 else word


def clean(text):
    text = text.lower().replace("×", "x").replace("-", " ")
    return re.sub(r"\bmilli(?:metres?|meters?)\b", "mm", re.sub(r"\bcenti(?:metres?|meters?)\b", "cm", text))


def as_count(token):
    return NUMBERS.get(token) or (int(token) if token.isdigit() else None)


def name_it(item, word, adjectives):
    item["noun"], item["adjectives"], item["plural"] = singular(word), adjectives, singular(word) != word


def numbers(text):
    """Every length in a text, as {"text", "values", "word", "change", "noun", "adjectives"}.
    noun is what the length belongs to, or None if that is not certain."""
    text = clean(text)
    found, groups = [], list(GROUP.finditer(text))
    marked, ends = [], []
    for m in groups:  # the length and the word that says which side it is
        after = re.match(r"\s*(?:in\s+)?([a-z]+)", text[m.end():])
        word = after.group(1) if after else ""
        ends.append(m.end() + after.end() if after and (word in WORDS or word in MORE) else m.end())
        marked.append(word)
    for i, m in enumerate(groups):
        scale = 10 if m.group(4) == "cm" else 1
        word = marked[i]
        item = {"text": text[m.start():ends[i]].strip(), "values": [float(v) * scale for v in m.groups()[:3] if v],
                "word": WORDS.get(word), "change": MORE.get(word), "noun": None, "adjectives": [], "distance": word in DISTANCE,
                "count": None, "then": None, "plural": False}
        # What stands before it. Earlier lengths become one sign, so "60 mm across and 40 mm high" reads as "§ and §".
        before, at = "", 0
        for j in range(i):
            before += text[at:groups[j].start()] + " § "
            at = ends[j]
        tokens = TOKEN.findall(before + text[at:m.start()])
        if tokens and singular(tokens[-1]) in WORDS or len(tokens) > 1 and tokens[-1] in ("of", "is", ":") and tokens[-2] in WORDS:
            # "with a height of 40 mm"
            while tokens and tokens[-1] in ("of", "is", ":"):
                tokens.pop()
            item["word"] = WORDS[singular(tokens.pop())]
            while tokens and (tokens[-1] in ("a", "an", "the", "its", "with", "has", "having", "and", "§", ",", "whose", "that", "of")
                              or singular(tokens[-1]) in WORDS):
                tokens.pop()
            if tokens and tokens[-1] not in STOP and tokens[-1].isalpha():
                name_it(item, tokens[-1], tokens[-4:-1])
        else:
            skipped = set()
            while tokens and (tokens[-1] in FILLER or tokens[-1] in ("§", ",") or tokens[-1] == "and" and "§" in tokens[-2:-1]):
                skipped.add(tokens.pop())
            last = tokens[-1] if tokens else ""
            if last and last not in ARTICLE and last not in STOP and re.match("[a-z]", last):
                name_it(item, last, tokens[-4:-1])
                item["count"] = next((as_count(t) for t in reversed(tokens[-4:-1]) if as_count(t)), None)
                item["plural"] |= "each" in tokens[-3:]
            else:  # "a 60 mm wide round table": the name comes after it
                words = []
                rest = text[ends[i]:groups[i + 1].start()] if i + 1 < len(groups) else text[ends[i]:]
                for t in TOKEN.findall(rest):
                    if not t.isalpha() or t in STOP:
                        break
                    words.append(t)
                if words and not item["distance"]:
                    name_it(item, words[-1], words[:-1])
                    item["count"] = as_count(last)
                elif re.match(r"\s*(?:diameter|height|width|depth|length|thickness|sides?|edges?)\b", text[m.end():]):
                    # "a round table with a 60 mm diameter", "a cube with 30 mm sides"
                    while tokens and tokens[-1] in ("a", "an", "the", "with", "has", "having", "and", "§", ",", "of", "in"):
                        tokens.pop()
                    if tokens and tokens[-1] not in STOP and tokens[-1].isalpha():
                        name_it(item, tokens[-1], tokens[-4:-1])
                elif i + 1 < len(groups) and re.fullmatch(r"\s*(,|and|, and)?\s*", rest) and (item["word"] or len(item["values"]) > 1):
                    item["then"] = i + 1  # "a 60 mm wide and 40 mm high table"
        if item["distance"]:
            item["noun"] = None
        found.append(item)
    for item in reversed(found):
        if item["then"] is not None:
            for key in ("noun", "adjectives", "plural"):
                item[key] = found[item["then"]][key]
    return found


def name_words(o):
    return [singular(w) for w in re.findall(r"[a-z]+", o["name"].lower())]


def owners(item, objects):
    """The objects a length belongs to. Empty if none fits or if it could be several different things."""
    noun, adjectives = item["noun"], item["adjectives"]
    if noun is None:
        return []
    fits = [o for o in objects if noun in name_words(o)]
    if not fits:
        fits = [o for o in objects if o["shape"] != "custom" and noun in [singular(w) for w in o["shape"].split("_")]]
    if not fits and noun in GROUND:
        fits = [o for o in objects if o.get("rests_on") is None and o["shape"] in ("block", "cylinder")]
    if len(fits) > 1:
        exact = [o for o in fits if name_words(o) == [noun]]  # "table", when there is also a "coffee_table"
        better = [o for o in fits if set(map(singular, adjectives)) & (set(name_words(o)) - {noun})]
        fits = better or exact or fits
    if len({tuple(name_words(o)) for o in fits}) > 1:
        return []
    if len(fits) > 1 and (not item["plural"] or item["count"] not in (None, len(fits))):
        return []  # "a mushroom 20 mm tall and two small ones": which one is it?
    return fits


# Which arguments give which side of a shape. x is along the width, z is up.
ROUND = {"cylinder", "round_table", "floor_lamp", "mushroom", "ball", "mug", "hollow_log"}


def arg_for(o, axis):
    s, args = o["shape"], o["args"]
    if s == "ball":
        return "diameter"
    if s == "hollow_log":
        return "length" if axis == 0 else "diameter" if axis == 1 else None
    if s == "mug":
        return (None, "diameter", "height")[axis]
    if s in ROUND:
        return ("diameter", "diameter", "height")[axis]
    if s == "staircase":
        return "width" if axis == 0 else None
    key = ("width", "depth", "height")[axis]
    return key if key in args else None


def extents(o):
    b = shapes.build_shape(o).bounding_box()
    return [b[3] - b[0], b[4] - b[1], b[5] - b[2]]


def axes_of(item, o, real):
    """{axis: value} for one length, or {} if the side is not certain."""
    values, word, s = item["values"], item["word"], o["shape"]
    near = [abs(r - values[0]) <= 0.5 for r in real]
    if len(values) == 3:
        return dict(enumerate(values))
    if len(values) == 2:
        if abs(real[0] - values[1]) <= 0.5 and abs(real[1] - values[0]) <= 0.5:
            return {0: values[1], 1: values[0]}  # the planner turned it round, which is fine
        return {0: values[0], 1: values[1]}
    v = values[0]
    if s == "ball":
        return {0: v, 1: v, 2: v}
    if word == "high":
        return {2: v}
    if word == "thick":
        return {2: v} if s == "block" and real[2] == min(real) else {1: v} if s == "hollow_log" else {}
    if s == "mug":
        return {1: v} if word in ("across", "wide") else {2: v} if word is None else {}
    if s == "hollow_log":
        return {0: v} if word == "long" else {1: v} if word else {}
    if s in ROUND and word in ("across", "wide", "deep", "long"):
        return {0: v, 1: v}
    if word == "deep":
        return {1: v}
    if word in ("across", "wide"):
        return {0: v} if near[0] or not near[1] else {1: v}
    if word == "long":
        return {0: v} if near[0] or not near[1] and real[0] >= real[1] else {1: v}
    if item["noun"] in SOLID:
        return {0: v, 1: v, 2: v}
    if item["noun"] in GROUND:
        return {0: v, 1: v} if v >= 10 else {2: v}  # "a 3 mm base" is about its thickness
    if any(near):  # "a 45 mm lamp" does not say which side
        return {near.index(True) if not near[2] else 2: v}
    side = real.index(max(real))
    return {0: v, 1: v} if s in ROUND and side < 2 else {side: v}


def set_side(o, axis, value):
    """Give an object the stated size. Models get such numbers wrong, code does not."""
    size = o.get("size") if isinstance(o.get("size"), list) else [None] * 3
    size[axis] = value
    o["size"] = size
    key = arg_for(o, axis)
    if key and key in o["args"]:
        o["args"][key] = value


def steps_of(o):
    return o.setdefault("steps", {})


def split_prompt(prompt):
    """(the first request, [later changes])"""
    first, *changes = str(prompt or "").split(EDIT)
    return first, changes


def apply(plan, prompt, original=None, movable=None):
    """Put the numbers of the prompt into the plan. Returns (records, conflicts).
    movable(name) is False for an object whose size a later change must not touch."""
    first, changes = split_prompt(prompt)
    objects = plan["objects"]
    for o in objects:  # these fields belong to code
        for key in ("stated", "steps", "hole_mm", "overhang"):
            o.pop(key, None)
    records, conflicts = [], []
    old = {o["name"]: o for o in original["objects"]} if original else {}
    scale = plan.get("scaled", 1)  # the whole scene was made smaller to fit the 200 mm limit
    for text, is_change in [(first, False)] + [(c, True) for c in changes]:
        latest = is_change and text == changes[-1]
        for item in numbers(text):
            record = {"text": item["text"], "belongs_to": item["noun"], "object": None, "sides": {},
                      "values": [] if item["distance"] else item["values"]}
            if not (is_change and item["change"]):
                records.append(record)
            if item["distance"]:
                continue
            if item["change"]:
                if latest and old:
                    grow(item, objects, old, record)
                    records.append(record)
                continue
            item["values"] = [round(v * scale, 3) for v in item["values"]]
            if item["noun"] in HOLES:
                hole(item, objects, record)
                continue
            if item["noun"] in ("step", "stair", "tread") and steps(item, objects, record):
                continue
            for o in owners(item, objects):
                if not is_change and changes and movable is not None and movable(o["name"]):
                    record["replaced"] = True  # a later change may give it another size
                    continue
                place(item, o, record, conflicts, is_change)
    for r in records:  # the report compares with the prompt itself
        r["sides"] = {k: round(v / scale, 2) if scale != 1 else v for k, v in r["sides"].items()}
    return records, conflicts


def place(item, o, record, conflicts, is_change):
    try:
        real = extents(o)
    except Exception:  # impossible values so far; the size is set below and explained later
        real = [o["args"].get(k) or 1 for k in ("width", "depth", "height")]
    if o["shape"] == "staircase" and item["word"] == "high":
        count = o["args"].get("steps") or 1  # the rail stands higher than the stairs
        o["args"]["rise"] = item["values"][0] / count
        steps_of(o)["rise"] = o["args"]["rise"]
        record["object"], record["sides"] = o["name"], {"steps": item["values"][0]}
        return
    if o["shape"] == "staircase" and item["word"] in ("long", "deep"):
        o["args"]["run"] = item["values"][0] / (o["args"].get("steps") or 1)
    sides = axes_of(item, o, real)
    stated = o.setdefault("stated", {})
    for axis, value in sides.items():
        key = "xyz"[axis]
        earlier = stated.get(key)
        if earlier and abs(earlier[0] - value) > 0.01 and not is_change:
            # "a 20 mm cube, 30 mm high": the number that names its side counts more
            keep = item if item["word"] and not earlier[2] else None
            used, other = (value, earlier[0]) if keep else (earlier[0], value)
            conflicts.append(f"CONTRADICTION: '{o['name']}' has two different sizes in the prompt, "
                             f"\"{earlier[1]}\" and \"{item['text']}\". {used:g} mm was used instead of {other:g} mm.")
            if not keep:
                continue
        stated[key] = [value, item["text"], bool(item["word"])]
        set_side(o, axis, value)
        record["sides"][key] = value
    if not stated:
        o.pop("stated")
    if record["sides"]:
        record["object"] = o["name"] if not record["object"] else f"{record['object']}, {o['name']}"


def grow(item, objects, old, record):
    """"make the bookshelf 10 mm taller": work out the new size from the scene before the change."""
    word, sign = item["change"]
    for o in owners(item, objects):
        before = old.get(o["name"])
        if before is None or before["shape"] != o["shape"] or o["shape"] == "staircase":
            continue
        real = extents(before)
        sides = axes_of({**item, "word": word, "values": [0.0], "noun": None}, o, real)
        for axis in sides:
            key = arg_for(o, axis)
            if key and key in o["args"]:
                value = round(before["args"][key] + sign * item["values"][0], 3)
                if value <= 0:
                    continue
                o["args"][key] = value
                size = o.get("size")
                if isinstance(size, list) and size[axis] is not None:
                    size[axis] = value
                record["object"] = o["name"]
                record["sides"]["xyz"[axis]] = value


def hole(item, objects, record):
    holders = [o for o in objects if o["args"].get("hole")] or [o for o in objects if o.get("holes")]
    if len(holders) != 1 or item["plural"] or item["word"] not in (None, "across", "wide"):
        return  # several holes, or how deep a hole is: not something to be sure about
    o = holders[0]
    o["hole_mm"] = item["values"][0]
    if "hole" in o["args"]:
        o["args"]["hole"] = item["values"][0]
    if o.get("holes") is None:
        o["holes"] = 1
    record["object"], record["sides"] = o["name"], {"hole": item["values"][0]}


def steps(item, objects, record):
    stairs = [o for o in objects if o["shape"] == "staircase"]
    if len(stairs) != 1 or len(item["values"]) != 1:
        return False
    o, args, value = stairs[0], stairs[0]["args"], item["values"][0]
    key = {"wide": "width", "across": "width", "high": "rise", "thick": "rise", "deep": "run", "long": "run"}.get(item["word"])
    if key is None:
        return False
    args[key] = value
    steps_of(o)[key] = value
    if item["count"]:
        args["steps"] = steps_of(o)["count"] = item["count"]
    known = steps_of(o)
    size = o.get("size") if isinstance(o.get("size"), list) else [None] * 3
    size[0] = known.get("width", size[0])
    if "count" in known and "run" in known:
        size[1] = known["count"] * known["run"]
    o["size"] = size
    record["object"], record["sides"] = o["name"], {"steps": value}
    return True


def drop_stale_sizes(plan, original, movable):
    """After "make the table bigger" the size that the first prompt gave no longer counts."""
    old = {o["name"]: o.get("size") for o in original["objects"]}
    for o in plan["objects"]:
        size, before = o.get("size"), old.get(o["name"])
        if not isinstance(size, list) or not isinstance(before, list) or not movable(o["name"]):
            continue
        tolerance, real = (0.05 if shapes.is_organic(o) else 0), extents(o)
        for axis in range(3):
            if size[axis] is not None and size[axis] == before[axis] and abs(real[axis] - size[axis]) > max(0.5, tolerance * size[axis]):
                size[axis] = None


# ---------- the proof in the report ----------

def _said_size(o, side):
    size = o.get("size")
    value = size["xyz".index(side)] if isinstance(size, list) else None
    return -1 if value is None else value


def proof(records, plan, results):
    """For every number in the prompt: what code did to confirm it."""
    by_name = {o["name"]: o for o in plan["objects"]}
    out = []
    for r in records:
        row = {"prompt_says": r["text"]}
        same = [c for c in results if c["check"] == "size" and c["passed"] and r.get("values")
                and all(any(e is not None and abs(e - v) < 0.01 for e in c["limit"]["expected"]) for v in r["values"])]
        if not r["object"] and same and not r.get("replaced"):  # the planner did place this number
            row.update(object=same[0]["target"], check="size", measured_by_code="yes", measured=same[0]["measured"], as_in_the_prompt=True)
            out.append(row)
            continue
        if not r["object"]:
            row["measured_by_code"] = "no" + (", it was changed later" if r.get("replaced") else "")
            out.append(row)
            continue
        names = [n for n in r["object"].split(", ") if n in by_name]
        kind = "through_hole_size" if "hole" in r["sides"] else "steps" if "steps" in r["sides"] else "size"
        mine = [c for c in results if c["check"] == kind and c["target"] in names]
        row["object"], row["check"] = r["object"], kind
        row["measured_by_code"] = "yes" if mine else "no"
        if not mine and kind == "size" and names:
            row["measured_by_code"], row["as_in_the_prompt"] = "no, this size was not kept", False
        if mine:
            row["measured"] = mine[0]["measured"] if len(mine) == 1 else {c["target"]: c["measured"] for c in mine}
            same = all(c["passed"] for c in mine)
            if kind == "size":  # a contradiction may have changed the size, so compare with the prompt itself
                same = same and all(
                    abs(_said_size(by_name[n], k) - v) < 0.01 for n in names for k, v in r["sides"].items())
            elif kind == "through_hole_size":
                same = same and all(abs(by_name[n].get("hole_mm", 0) - r["sides"]["hole"]) < 0.01 for n in names)
            row["as_in_the_prompt"] = same
        out.append(row)
    return out
