"""Bind local material color arguments to a previously qualified Three.js scene graph.

The compiler supplies mesh→geometry and mesh→material ownership in material_meshes().
The prompt supplies the spatial and presentation context. Matching preserves that context
and substitutes only explicit, qualified color arguments. RGB values are sRGB integers.
"""
from hashlib import sha256
import colorsys
from collections import Counter
import re


SCHEMA = "anpm.scene-color-binding.v1"
FIXED = "anpm.scene-fixed-composition.v1"
# A small standard CSS color vocabulary. An explicit RGB hex value is also supported.
COLORS = {
    "black": 0x000000, "white": 0xffffff, "gray": 0x808080, "grey": 0x808080,
    "silver": 0xc0c0c0, "red": 0xff0000, "maroon": 0x800000, "orange": 0xffa500,
    "gold": 0xffd700, "yellow": 0xffff00, "olive": 0x808000, "lime": 0x00ff00,
    "green": 0x008000, "teal": 0x008080, "cyan": 0x00ffff, "aqua": 0x00ffff,
    "blue": 0x0000ff, "navy": 0x000080, "purple": 0x800080, "violet": 0xee82ee,
    "magenta": 0xff00ff, "fuchsia": 0xff00ff, "pink": 0xffc0cb, "brown": 0xa52a2a,
    "coral": 0xff7f50, "salmon": 0xfa8072, "turquoise": 0x40e0d0, "ivory": 0xfffff0,
    "indigo": 0x4b0082, "lavender": 0xe6e6fa,
}
# Shape terms describe Three.js primitives; these mappings supply no geometry or assets.
ALIASES = {
    "torus": {"ring"}, "sphere": {"ball"}, "box": {"cube", "cuboid"},
    "tetrahedron": set(), "cylinder": set(), "capsule": set(), "cone": set(),
    "circle": set(), "plane": set(), "octahedron": set(), "dodecahedron": set(),
    "icosahedron": set(),
}
SHAPES = {word for shape, aliases in ALIASES.items() for word in {shape, *aliases}}
DIFFUSE_MATERIALS = {
    "MeshBasicMaterial", "MeshStandardMaterial", "MeshPhysicalMaterial", "MeshPhongMaterial",
    "MeshLambertMaterial", "MeshToonMaterial",
}
SHADES = {"pale", "dark", "light", "deep", "bright", "cobalt", "tangerine", "emerald"}
TOKEN = re.compile(r"#[\da-fA-F]+\b|[a-zA-Z]+(?:-[a-zA-Z]+)*|[0-9]+|[^\s]")
HEX = re.compile(r"#[a-f0-9]{3}(?:[a-f0-9]{3})?")


def _tokens(prompt):
    if not isinstance(prompt, str) or not 0 < len(prompt.strip()) <= 4096:
        return []
    words = TOKEN.findall(prompt.strip().casefold())
    if words and words[0] in {"create", "make", "draw", "render", "show"}:
        words[0] = "<render>"
    if words and words[-1] == ".":
        words.pop()
    return words


def _rgb(word):
    if HEX.fullmatch(word):
        digits = word[1:]
        return int(digits if len(digits) == 6 else "".join(c * 2 for c in digits), 16)
    return COLORS.get(word)


def _teacher_color(words, noun_index):
    """Return appearance words immediately modifying this noun and their hue anchor."""
    if noun_index < 1:
        return None
    color = words[noun_index - 1]
    hue = color.split("-")[-1]
    if _rgb(hue) is None:
        return None
    start = noun_index - 1
    if start and words[start - 1] in SHADES:
        start -= 1
    return start, tuple(words[start:noun_index]), hue


def _hsv(rgb):
    return colorsys.rgb_to_hsv(*(((rgb >> shift) & 255) / 255 for shift in (16, 8, 0)))


def _agrees(hue, actual):
    claimed = _rgb(hue)
    if HEX.fullmatch(hue):
        return claimed == actual
    h, s, v = _hsv(claimed)
    ah, saturation, value = _hsv(actual)
    if s < 0.10:
        if saturation > 0.22:
            return False
        if hue == "white":
            return value >= 0.8
        if hue == "black":
            return value <= 0.25
        return 0.15 < value < 1.0
    if hue == "violet":
        # CSS violet is a light red-violet. Inkling also uses blue-violet for
        # the same word. At the red end exclude vivid magenta. Exact hex
        # constraints were handled above and never use this category.
        degrees = ah * 360
        return (saturation >= 0.13 and value >= 0.12 and
                (255 <= degrees <= 280 or (280 < degrees <= 312 and saturation <= 0.72)))
    distance = abs(ah - h)
    return saturation >= 0.13 and value >= 0.12 and min(distance, 1.0-distance) * 360 <= 24


def _shape_words(mesh):
    geometry = mesh.get("geometry", "")
    if not isinstance(geometry, str) or not geometry.endswith("Geometry"):
        return set()
    base = geometry[:-8].casefold()
    return {base, *ALIASES.get(base, ())}


def learn(prompt, meshes):
    """Return a JSON-safe context and color port descriptor, or None on missing evidence."""
    words = _tokens(prompt)
    if not words or not isinstance(meshes, list) or not meshes:
        return None
    if any(not isinstance(mesh, dict) or type(mesh.get("material_id")) is not int for mesh in meshes):
        return None
    if {"not", "without", "neither", "either", "or"} & set(words):
        return None
    owners = Counter(mesh["material_id"] for mesh in meshes)
    ports = []
    holes = {}
    observed = set()
    shapes = set().union(*(_shape_words(mesh) for mesh in meshes))
    names = {}
    for mesh in meshes:
        name = str(mesh.get("object") or "").casefold()
        if re.fullmatch(r"[a-z]{2,}", name) and _shape_words(mesh):
            names.setdefault(name, []).append(mesh)
    if (set(words) & SHAPES) - shapes:
        return None
    for index, noun in enumerate(words):
        color = _teacher_color(words, index)
        if color is None:
            continue
        if noun in shapes:
            matches = [mesh for mesh in meshes if noun in _shape_words(mesh)]
            authority = "geometry"
        elif noun in names:
            matches = names[noun]
            authority = "teacher_mesh_name"
        else:
            continue
        start, spelling, hue = color
        fragments = [piece for word in spelling for piece in word.split("-")]
        if {"and", "or", "not"} & set(fragments) or sum(_rgb(piece) is not None for piece in fragments) > 1:
            return None
        if start >= 2 and words[start-1] == "and" and _rgb(words[start-2].split("-")[-1]) is not None:
            return None
        if len(matches) != 1:
            # A shared shape class needs additional evidence to resolve its roles.
            return None
        mesh = matches[0]
        if mesh.get("material") not in DIFFUSE_MATERIALS or type(mesh.get("mesh_id")) is not int:
            return None
        material = mesh["material_id"]
        mesh_name = str(mesh.get("object") or "").casefold()
        if mesh_name in SHAPES and mesh_name not in _shape_words(mesh):
            return None
        if type(material) is not int or material < 0 or material in observed or owners[material] != 1:
            return None
        actual = mesh.get("color")
        if type(actual) is not int or not 0 <= actual <= 0xffffff or not _agrees(hue, actual):
            return None
        ports.append(dict(noun=noun, grounding=authority, geometry=mesh["geometry"], object=mesh_name,
                          mesh_id=mesh["mesh_id"], material_id=material, teacher_rgb=actual, wording=list(spelling)))
        holes[start] = (len(spelling), material)
        observed.add(material)
    if not ports:
        # No adjustable input was requested. Bind only this complete input
        # to its compiled construction graph. A named color without an
        # identified material owner must continue to defer.
        if (words[0] not in {"generate", "<render>"} or len(words) < 3 or
                not any(_shape_words(m) and type(m.get("mesh_id")) is int and
                        m.get("material") in DIFFUSE_MATERIALS for m in meshes) or
                any(_rgb(part) is not None for word in words for part in word.split("-"))):
            return None
        title = words[1:words.index("with") if "with" in words else 9][:8]
        return {"schema": FIXED, "prompt_digest": sha256(prompt.encode("utf-8")).hexdigest(),
                "template": title, "ports": []}
    template = []
    index = 0
    while index < len(words):
        if index in holes:
            length, material = holes[index]
            template.append(material)
            index += length
        else:
            template.append(words[index])
            index += 1
    return dict(schema=SCHEMA, template=template, ports=ports)


def _read_argument(tokens, index, port, learned_colors):
    original = port["wording"]
    if tokens[index:index + len(original)] == original:
        return port["teacher_rgb"], len(original)
    if index < len(tokens):
        explicit = _rgb(tokens[index])
        if explicit is not None:
            return explicit, 1
    for form, values in learned_colors:
        if tokens[index:index + len(form)] == list(form):
            return (next(iter(values)) if len(values) == 1 else None), len(form)
    return None, 0


def _template_bind(words, descriptor):
    ports = {port["material_id"]: port for port in descriptor["ports"]}
    colors = {}
    for port in ports.values():
        colors.setdefault(tuple(port["wording"]), set()).add(port["teacher_rgb"])
    learned_colors = sorted(colors.items(), key=lambda pair: -len(pair[0]))
    index = 0
    overrides = {}
    for item in descriptor["template"]:
        if isinstance(item, str):
            if index >= len(words) or words[index] != item:
                return None
            index += 1
        else:
            port = ports[item]
            value, length = _read_argument(words, index, port, learned_colors)
            if value is None:
                return None
            if value != port["teacher_rgb"]:
                overrides[item] = value
            index += length
    return overrides if index == len(words) else None


def bind_with_evidence(prompt, descriptor):
    """Return verified RGB changes and the binding method. A semantic miss returns None."""
    words = _tokens(prompt)
    if words and descriptor and descriptor.get("schema") == FIXED:
        if descriptor.get("prompt_digest") == sha256(prompt.encode("utf-8")).hexdigest():
            return {}, {"kind": "fixed_composition"}
        return None
    if not words or not descriptor or descriptor.get("schema") != SCHEMA:
        return None
    overrides = _template_bind(words, descriptor)
    if overrides is not None:
        return overrides, {"kind": "material_template"}
    from scene_constraints import equivalent
    return equivalent(words, descriptor, _shape_words, _rgb)


def bind(prompt, descriptor):
    """Return material-ID→RGB overrides. An unchanged scene returns {}, a miss returns None."""
    result = bind_with_evidence(prompt, descriptor)
    return result[0] if result is not None else None
