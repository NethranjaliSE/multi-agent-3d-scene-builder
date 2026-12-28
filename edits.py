"""Keeps an edit to what was asked. Plain code compares the plan before and after, for every setup.

"Move the lamp onto the table" may change where the lamp stands, but not how big it is, and
nothing at all about the sofa. When the words of a request are not clear, nothing is blocked.
"""
import re

import measures

PARTS = re.compile(r"[,;.]|\band\b|\bthen\b|\bbut\b|\bwhile\b")
SIDES = {"wide": r"wide|wider|width|narrow|narrower|across", "high": r"tall|taller|high|higher|height|short|shorter|lower",
         "deep": r"deep|deeper|depth", "long": r"long|longer|length", "thick": r"thick|thicker|thin|thinner|thickness"}
ANY = r"big|bigger|large|larger|small|smaller|size|sizes|scale|twice|double|half|shrink|enlarge|grow|resize"
MOVE = (r"move|put|place|shift|swap|slide|bring|stand|set|turn|rotate|face|onto|on|side|next|left|right|behind|front|closer|"
        r"away|centre|center|middle|corner|beside|between|apart|switch|exchange|under|towards")
NEW = r"add|another|second|third|more|extra|new|remove|delete|replace|without|take away|get rid|instead|change|turn .* into"
ARGS = {"wide": {"width", "diameter", "length"}, "high": {"height", "rise", "diameter"}, "deep": {"depth", "diameter", "run"},
        "long": {"length", "width", "depth", "run"}, "thick": {"height", "depth", "wall", "top", "leg", "pole", "board", "diameter"}}


def has(words, text):
    return re.search(rf"\b(?:{words})\b", text) is not None


PLACES = set("left right front back side other middle centre center corner edge top bottom same room scene base opposite far near "
             "very whole viewer end first last height width size depth".split())


def is_called(o, word):
    """"shelf" also means the object called bookshelf."""
    return any(word == w or len(word) > 3 and w.endswith(word) for w in measures.name_words(o))


def speaks_of_something_unknown(text, objects):
    """True for "move the couch" when the object is called sofa: then code cannot tell what may change."""
    for m in re.finditer(r"\b(?:the|a|an|my|its|this|that)\s+(.*)", text):
        words = [measures.singular(w) for w in re.findall("[a-z]+", m.group(1))[:3]]
        if words and words[0] not in PLACES and not any(
                is_called(o, w) or w in o["shape"].split("_") for w in words for o in objects):
            return True
    return False


def mentioned(text, objects):
    """Names of the objects a piece of text speaks of, in that order."""
    at, words = {}, [(m.start(), measures.singular(m.group())) for m in re.finditer("[a-z]+", text)]
    for i, (start, word) in enumerate(words):
        fits = [o for o in objects if is_called(o, word)] or [
            o for o in objects if o["shape"] != "custom" and word in [measures.singular(w) for w in o["shape"].split("_")]]
        if len(fits) > 1 and i:  # "coffee table", when there is also a dining table
            fits = [o for o in fits if words[i - 1][1] in measures.name_words(o)] or [
                o for o in fits if measures.name_words(o) == [word]] or fits
        for o in fits:
            at.setdefault(o["name"], start)
    return sorted(at, key=at.get)


def scope(request, objects):
    """{object: {"any"}, {"high", ...} or set()}: what the request lets change about the size of an object.
    An empty set means that it may only move. Objects that are not in the answer may not change at all.
    Returns None if the request names no object, because then code cannot tell."""
    found, kinds, last = {}, {"any"}, []
    text = measures.clean(request)
    for part in PARTS.split(text):
        if not part.strip():
            continue
        names = mentioned(part, objects)
        if not has(NEW, part) and speaks_of_something_unknown(part, objects):
            return None
        sides = {k for k, words in SIDES.items() if has(words, part)}
        if has(ANY, part) or has(NEW, part):
            new = {"any"}
        elif sides:
            new = sides
        elif has(MOVE, part):
            new = set()
        else:  # "swap the lamp and THE SOFA" goes on with what was said before
            new = kinds if found else {"any"}
        if len(names) > 1 and not has(r"swap|switch|exchange|both", part):
            names = names[:1]  # "the other side of the sofa" does not ask to change the sofa
        for n in names or last:
            found[n] = found.get(n, set()) | new
        kinds, last = new, names or last
    return found or None


def may_resize(changes, objects, name):
    """True if any of the changes asked for so far may give this object another size."""
    for request in changes:
        found = scope(request, objects)
        if found is None or found.get(name):
            return True
    return False


def not_asked_for(request, old, new):
    """What differs between two plans although nobody asked for it, in words for the model."""
    allowed = scope(request, old["objects"])
    if allowed is None:
        return []
    before, after = ({o["name"]: o for o in p["objects"]} for p in (old, new))
    text, out = measures.clean(request), []
    if not has(NEW, text):
        for n in sorted(before.keys() ^ after.keys()):
            out.append(f"{n} was {'removed' if n in before else 'added'}, but the request does not ask for that")

    def place(o):
        return [o.get("x", 0), o.get("y", 0), o.get("turn", 0), o.get("rests_on")]

    def follows(name):  # what stands on something that changes has to go with it
        at = after[name].get("rests_on")
        while at in after:
            if at in allowed:
                return True
            at = after[at].get("rests_on")
        return False
    for n in before.keys() & after.keys():
        a, b, may = before[n], after[n], allowed.get(n)
        if may == {"any"} or may and "any" in may:
            continue
        keys = set().union(*(ARGS[k] for k in may)) if may else set()
        wrong = [k for k in a["args"].keys() | b["args"].keys() if a["args"].get(k) != b["args"].get(k) and k not in keys]
        if a["shape"] != b["shape"] or a.get("describe") != b.get("describe") or a.get("code") != b.get("code"):
            wrong.append("shape")
        if wrong:
            values = ", ".join(f"{k} {a['args'].get(k)} -> {b['args'].get(k)}" if k != "shape" else "its shape" for k in sorted(wrong))
            out.append(f"{n}: {values} was changed, but the request does not ask for that. " + (
                "It only asks to move it, so keep its size and shape" if may is not None and not may else "Put the old value back"))
        if may is None and place(a) != place(b) and not follows(n):
            out.append(f"{n} was moved, but the request does not ask for that. Leave it where it was")
    return [f"NOT ASKED FOR: {line}." for line in sorted(out)]
