"""Closed linguistic grammar for equivalence of a two-subject still life.

The scene's objects and material arguments come from the admitted descriptor.
A successful parse accounts for each clause. Geometry, camera and illumination
are invariants; only previously grounded RGB arguments can change.
"""
from dataclasses import dataclass, field
import re


class OutsideGrammar(ValueError):
    pass


ARTICLE = r"(?:(?:a|an|the) )?"
SIZE = {"large": "large", "big": "large", "small": "small", "smaller": "smaller",
        "larger": "larger", "tiny": "tiny"}
ORIENTATION = {"upright": "upright", "vertical": "upright", "horizontal": "horizontal",
               "flat": "flat", "tilted": "tilted"}
HEAD = re.compile(r"<render> (?:a |an )?(?P<genre>(?:studio )?(?:still life|still-life|scene))"
                  r"(?: : | (?:with|of) | (?=[.;])|$)")
ON_SURFACE = re.compile(r" (?:stands on|standing on|rests on|resting on|sits on|sitting on|is on|on) ")
POSITION = re.compile(r"(?:put|place|position|set) ")
RELATION_START = re.compile(r" (?=in front\b|behind\b|to (?:the |its )?(?:right|left)\b)")
SET_BREAK = re.compile(r" , (?:and )?| and ")
CAMERA = re.compile(r"(?:(?:view|show|frame) (both (?:objects|subjects)|the scene) (?:at|from) "
                    r"(?:a )?slight angle|(?:a )?slightly angled (?:view|viewpoint|camera angle))"
                    r"(?P<visibility>.*)")
HOLE = re.compile(r"(?: so (?:that )?the (?:hole|opening) (?:is|stays|remains) visible|"
                  r" to (?:show|reveal) the (?:hole|opening)| with the (?:hole|opening) visible)")
SHADOW = re.compile(r"(?:a )?(soft|hard) shadows?")
BACKGROUND = re.compile(r"(?:a )?(cool|warm|neutral)(?:-toned)? (?:background|backdrop)")


def without_article(text):
    return re.sub(r"^(?:the|an|a) ", "", text, count=1)


def color_form(text):
    return tuple("gray" if word == "grey" else word
                 for word in text.replace("-", " ").split())


class PortIndex:
    def __init__(self, ports, shape_words, rgb):
        self.rgb = rgb
        self.ids = {}
        self.names = {}
        self.spellings = {}
        for port in ports:
            mid = port["material_id"]
            self.ids[mid] = port
            aliases = shape_words(port)
            names = {port["noun"]}
            if port["noun"] in aliases:
                names.update(aliases)
            for name in names:
                self.names.setdefault(name, set()).add(mid)
            spelling = color_form(" ".join(port["wording"]))
            self.spellings.setdefault(spelling, set()).add(port["teacher_rgb"])

    def role(self, noun):
        candidates = self.names.get(noun, ())
        if len(candidates) != 1:
            raise OutsideGrammar
        return next(iter(candidates))

    def color(self, words, mid):
        spelling = color_form(" ".join(words))
        port = self.ids[mid]
        if spelling == color_form(" ".join(port["wording"])):
            return port["teacher_rgb"]
        if len(spelling) == 1 and (value := self.rgb(spelling[0])) is not None:
            return value
        learned = self.spellings.get(spelling, ())
        if len(learned) == 1:
            return next(iter(learned))
        raise OutsideGrammar


@dataclass
class Frame:
    genre: str
    objects: dict = field(default_factory=dict)
    colors: dict = field(default_factory=dict)
    relations: set = field(default_factory=set)
    view: tuple | None = None
    shadow: str | None = None
    background: str | None = None

    def invariant(self):
        return self.genre, self.objects, self.relations, self.view, self.shadow, self.background


def parse_subject(text, index, frame):
    words = without_article(text).split()
    if len(words) < 2:
        raise OutsideGrammar
    mid = index.role(words.pop())
    if mid in frame.objects:
        raise OutsideGrammar
    attrs = {}
    color = []
    for word in words:
        key = "size" if word in SIZE else "orientation" if word in ORIENTATION else None
        if key:
            if key in attrs:
                raise OutsideGrammar
            attrs[key] = (SIZE if key == "size" else ORIENTATION)[word]
        else:
            color.append(word)
    if not color:
        raise OutsideGrammar
    frame.objects[mid] = attrs
    frame.colors[mid] = index.color(color, mid)
    return mid


def support(text, index, frame):
    words = without_article(text).split()
    if not words:
        raise OutsideGrammar
    if words[-1] in index.names:
        mid = parse_subject(text, index, frame)
        return ("material", mid)
    # Early descriptors kept noneditable support surfaces as literal source words.
    # Compare a complete constrained noun phrase; never infer a new port for it.
    if not re.fullmatch(r"(?:[a-z]+(?:-[a-z]+)? ){0,3}[a-z]+", " ".join(words)):
        raise OutsideGrammar
    return ("fixed surface", " ".join("gray" if w == "grey" else w for w in words))


def relation(text, index, primary):
    axis = re.fullmatch(r"(in front|behind)(?: (?:of )?(.*))?", text)
    if axis:
        direction = "front" if axis[1] == "in front" else "behind"
        target = axis[2]
    else:
        side = re.fullmatch(r"(?:to|on) (?:its (right|left)|the (right|left)(?: side)? of (.+))", text)
        if not side:
            raise OutsideGrammar
        direction = side[1] or side[2]
        target = side[3]
    if not target or target == "it":
        # In this grammar the supported subject is the only other foreground
        # object. The supporting surface is excluded from directional deixis.
        return direction, primary
    return direction, index.role(without_article(target))


def set_view(text, frame, foreground, index):
    camera = CAMERA.fullmatch(text)
    if not camera:
        return False
    if frame.view is not None:
        raise OutsideGrammar
    goal = None
    if camera["visibility"]:
        if not HOLE.fullmatch(camera["visibility"]):
            raise OutsideGrammar
        rings = [mid for mid in foreground if index.ids[mid]["geometry"] in ("TorusGeometry", "RingGeometry")]
        if len(rings) != 1:
            raise OutsideGrammar
        goal = ("opening visible", rings[0])
    # An untargeted whole-scene viewpoint covers the same two foreground subjects.
    frame.view = ("slight angle", tuple(sorted(foreground)), goal)
    return True


def presentation(sentence, frame, foreground, index):
    if sentence.startswith("use "):
        sentence = sentence[4:]
    for clause in SET_BREAK.split(sentence):
        shadow = SHADOW.fullmatch(clause)
        back = BACKGROUND.fullmatch(clause)
        if shadow and frame.shadow is None:
            frame.shadow = shadow[1]
        elif back and frame.background is None:
            frame.background = back[1]
        elif not set_view(clause, frame, foreground, index):
            raise OutsideGrammar


def parse(tokens, index):
    text = " ".join(tokens)
    heading = HEAD.match(text)
    if not heading:
        raise OutsideGrammar
    frame = Frame(genre=heading["genre"].replace("-", " "))
    remaining = text[heading.end():]
    if remaining.startswith((". ", "; ")):
        remaining = remaining[2:]
    clauses = re.split(r" [.;] ", remaining)
    if len(clauses) < 2:
        raise OutsideGrammar
    pair = ON_SURFACE.split(clauses[0], maxsplit=1)
    if len(pair) != 2:
        raise OutsideGrammar
    primary = parse_subject(pair[0], index, frame)
    surface = support(pair[1], index, frame)
    frame.relations.add((primary, "on", surface))
    placement = POSITION.match(clauses[1])
    if not placement:
        raise OutsideGrammar
    mobile = RELATION_START.split(clauses[1][placement.end():], maxsplit=1)
    if len(mobile) != 2:
        raise OutsideGrammar
    secondary = parse_subject(mobile[0], index, frame)
    axes = set()
    for item in mobile[1].split(" and "):
        direction, target = relation(item, index, primary)
        axis = "depth" if direction in ("front", "behind") else "side"
        if target != primary or axis in axes:
            raise OutsideGrammar
        axes.add(axis)
        frame.relations.add((secondary, direction, ("material", target)))
    if frame.objects[secondary].get("size") in ("smaller", "larger"):
        frame.relations.add((secondary, frame.objects[secondary]["size"] + " than", ("material", primary)))
    for sentence in clauses[2:]:
        presentation(sentence, frame, (primary, secondary), index)
    return frame


def equivalent(tokens, descriptor, shape_words, rgb):
    index = PortIndex(descriptor["ports"], shape_words, rgb)
    original = []
    for entry in descriptor["template"]:
        if isinstance(entry, int):
            original.extend(index.ids[entry]["wording"])
        else:
            original.append(entry)
    try:
        source = parse(original, index)
        request = parse(tokens, index)
    except OutsideGrammar:
        return None
    if source.invariant() != request.invariant() or set(source.colors) != set(request.colors):
        return None
    changes = {mid: new for mid, new in request.colors.items() if new != index.ids[mid]["teacher_rgb"]}
    roles = [dict(noun=index.ids[mid]["noun"], mesh_id=index.ids[mid]["mesh_id"], material_id=mid,
                  geometry=index.ids[mid]["geometry"], requested_rgb=request.colors[mid], **attrs)
             for mid, attrs in request.objects.items()]
    relationships = [dict(subject=mid, relation=op, target_type=target[0], target=target[1])
                     for mid, op, target in sorted(request.relations)]
    evidence = dict(kind="typed_constraints", scene=request.genre, objects=roles,
                    relations=relationships, view=request.view, shadow=request.shadow, background=request.background)
    return changes, evidence
