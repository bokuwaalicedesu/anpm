"""Qualify and reuse a local horizontal relation from two independently supplied scene graphs.

The caller supplies an actual completed teacher render and an admitted target program.
This module only decodes numerical operations; it never evaluates generated JavaScript.
"""
from __future__ import annotations

from hashlib import sha256
from itertools import product
import math
import re

import scene_binding as colors
from scene_program import inspect_scene


SCHEMA = "anpm.scene-horizontal-relation.v1"
# Semantic guard vocabulary, independent of learned phrases. Every linking word
# must express placement, deixis or grammatical agreement. A correct horizontal
# ordering alone cannot establish extra properties such as contact or distance.
PLACEMENT = frozenset("""on to at the a an its of hand side is lies sits stands positioned placed
                         located standing sitting lying set left right lefthand righthand""".split())
REQUEST = re.compile(
    r"(?:please )?(?:draw|render|show|create|make|depict|illustrate) (?:an? (?:image|picture|rendering) of )?"
    r"(?:(?:a|an|the) )?(?P<c1>#[a-f0-9]{3}(?:[a-f0-9]{3})?|[a-z]+) (?P<n1>[a-z]+) "
    r"(?P<rel>[a-z -]+?) (?:(?:a|an|the) )?(?P<c2>#[a-f0-9]{3}(?:[a-f0-9]{3})?|[a-z]+) "
    r"(?P<n2>[a-z]+)[.!]?"
)


def _phrase(text):
    words = text.replace("-", " ").split()
    if not 1 <= len(words) <= 10 or not set(words) <= PLACEMENT:
        return None
    directions = [word for word in words if word in ("left", "right", "lefthand", "righthand")]
    if len(directions) != 1:
        return None
    return " ".join(words), ("L" if directions[0].startswith("left") else "R")


def parse_request(prompt):
    """Extract two complete role/color slots and one guarded relation candidate."""
    if not isinstance(prompt, str) or not 0 < len(prompt) <= 450:
        return None
    text = " ".join(prompt.lower().split())
    m = REQUEST.fullmatch(text)
    if not m:
        return None
    relation = _phrase(m["rel"])
    if not relation:
        return None
    roles = []
    for color, noun in ((m["c1"],m["n1"]), (m["c2"],m["n2"])):
        rgb = colors._rgb(color)
        if rgb is None or noun not in colors.SHAPES:
            return None
        roles.append({"noun":noun, "color":color, "rgb":rgb})
    if roles[0]["noun"] == roles[1]["noun"]:
        return None
    return {"phrase":relation[0], "roles":roles, "axis":"horizontal"}


def _dot(a,b):
    return sum(x*y for x,y in zip(a,b))


def _unit(v):
    length = math.sqrt(_dot(v,v))
    if length <= 1e-9:
        raise ValueError("Degenerate camera direction")
    return [x/length for x in v]


def _cross(a,b):
    return [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]]


def _rotated(point, angles):
    # Three.js Object3D defaults to Euler XYZ: local Z, then Y, then X.
    x,y,z = point
    a,b,c = angles
    x,y = x*math.cos(c)-y*math.sin(c), x*math.sin(c)+y*math.cos(c)
    x,z = x*math.cos(b)+z*math.sin(b), -x*math.sin(b)+z*math.cos(b)
    y,z = y*math.cos(a)-z*math.sin(a), y*math.sin(a)+z*math.cos(a)
    return x,y,z


def _extent(node):
    args = node["inputs"]
    def arg(i, default):
        return args[i] if i < len(args) else default
    kind = node["primitive"]
    if kind == "BoxGeometry":
        return tuple(arg(i,1)/2 for i in range(3))
    if kind in ("SphereGeometry", "DodecahedronGeometry"):
        return (arg(0,1),)*3
    if kind == "TorusGeometry":
        radius,tube = arg(0,1),arg(1,0.4)
        return radius+tube,radius+tube,tube
    if kind in ("CylinderGeometry","ConeGeometry"):
        radius = max(arg(0,1),arg(1,1)) if kind=="CylinderGeometry" else arg(0,1)
        height = arg(2,1) if kind=="CylinderGeometry" else arg(1,1)
        return radius,height/2,radius
    if kind == "PlaneGeometry":
        return arg(0,1)/2,arg(1,1)/2,0
    raise ValueError("Unsupported geometry envelope")


def _geometry(parsed,program,descriptor,teacher):
    graph = inspect_scene(program)
    nodes, meshes = graph["nodes"], graph["ports"]
    returned=nodes[-1]["inputs"]
    scene,camera = (arg["ref"] for arg in returned)
    if not 2 <= len(meshes) <= 6:
        raise ValueError("Expected two subjects and bounded incidental ground geometry")
    source_roles = None
    if descriptor is not None:
        ports = descriptor["ports"]
        if len(ports) != 2:
            raise ValueError("Expected an admitted two-subject source")
        by_id={p["material_id"]:p["wording"] for p in ports}
        original=[]
        for token in descriptor["template"]:
            if type(token) is int:
                original.extend(by_id[token])
            else:
                original.append("draw" if token=="<render>" else token)
        source_roles = parse_request(" ".join(original).replace(" .","."))
        if not source_roles:
            raise ValueError("The target source has additional constraints or unsupported syntax")

    # Require two unique material owners with real typed geometry in the scene.
    claims = []
    material_ids = [m["material_id"] for m in meshes]
    for req in parsed["roles"]:
        matches = [m for m in meshes if req["noun"] in colors._shape_words(m)]
        if len(matches)!=1:
            raise ValueError("Ambiguous shape")
        mesh = matches[0]
        mid = mesh["material_id"]
        material = nodes[mid]
        options = material["inputs"][0] if material["inputs"] else {}
        if (material_ids.count(mid)!=1 or mesh["material"] not in colors.DIFFUSE_MATERIALS
                or options.get("opacity",1)<1 or options.get("wireframe") or options.get("emissive",0)):
            raise ValueError("Unproven diffuse color ownership")
        if teacher and not colors._agrees(req["color"],mesh["color"]):
            raise ValueError("Teacher color disagrees with its role")
        if descriptor is not None:
            ports = [p for p in descriptor["ports"] if p["material_id"]==mid and p["mesh_id"]==mesh["mesh_id"]
                     and p["geometry"]==mesh["geometry"] and p["teacher_rgb"]==mesh["color"]]
            if len(ports)!=1:
                raise ValueError("Role lacks an admitted material port")
        claims.append(mesh)
    if claims[0]["mesh_id"] == claims[1]["mesh_id"]:
        raise ValueError("Both arguments identify one subject")
    pos,scale,rot = {},{},{}
    parents = {}
    forward = [0,0,-1]
    mesh_ids = {m["mesh_id"] for m in meshes}
    for n in nodes:
        op, args = n["primitive"],n["inputs"]
        if op == "add":
            for child in args[1:]:
                parents[child["ref"]] = args[0]["ref"]
        elif op == "lookAt":
            owner=args[0]["ref"]
            if owner == camera:
                forward = _unit([t-v for t,v in zip(args[1:],pos.get(camera,(0,0,0)))])
            elif owner in mesh_ids or nodes[owner]["primitive"] in ("Scene","Group"):
                raise ValueError("Unsupported object lookAt")
        elif op.startswith(("position.","rotation.","scale.")):
            prop, sub = op.split(".")
            owner=args[0]["ref"]
            if owner==camera and prop in ("rotation","scale"):
                raise ValueError("Unsupported camera transform")
            table = {"position":pos,"rotation":rot,"scale":scale}[prop]
            values=table.setdefault(owner,[1,1,1] if prop=="scale" else [0,0,0])
            if sub=="set":
                values[:]=args[1:]
            else:
                values["xyz".index(sub)]=args[1]
    if camera in parents and parents[camera]!=scene:
        raise ValueError("Camera parent transform unavailable")
    for n in nodes:
        if n["primitive"] in ("Group","Scene") and (
            any(rot.get(n["id"],(0,0,0))) or scale.get(n["id"],[1,1,1])!=[1,1,1]
            or (n["id"]==scene and any(pos.get(scene,(0,0,0))))):
            raise ValueError("Unsupported parent transform")
    eye=pos.get(camera,(0,0,0))
    right=_unit(_cross(forward,(0,1,0)))
    up=_cross(right,forward)
    c=nodes[camera]
    if c["primitive"] not in ("PerspectiveCamera","OrthographicCamera"):
        raise ValueError("Unsupported camera")
    args=c["inputs"]
    near,far=args[-2:]
    if not 0<near<far:raise ValueError("Invalid clipping planes")
    subject_ids={m["mesh_id"] for m in claims}
    def corners(mesh):
        i=mesh["mesh_id"]
        geometry=nodes[nodes[i]["inputs"][0]["ref"]]
        half=_extent(geometry)
        if min(half)<0 or (i in subject_ids and min(half)<=0):raise ValueError("Degenerate subject envelope")
        local=scale.get(i,(1,1,1))
        if min(local)<=0:raise ValueError("Unsupported scale")
        size=[a*b for a,b in zip(half,local)]
        origin=list(pos.get(i,(0,0,0)))
        parent=parents[i]
        while parent!=scene:
            origin=[a+b for a,b in zip(origin,pos.get(parent,(0,0,0)))]
            parent=parents[parent]
        for sign in product((-1,1),repeat=3):
            delta=_rotated([a*b for a,b in zip(size,sign)],rot.get(i,(0,0,0)))
            yield [a+b for a,b in zip(origin,delta)]
    def bounds(mesh):
        projected=[]
        heights=[]
        for world in corners(mesh):
            rel=[a-b for a,b in zip(world,eye)]
            depth=_dot(rel,forward)
            if not near<depth<far:raise ValueError("Subject crosses a camera clipping plane")
            x,y=_dot(rel,right),_dot(rel,up)
            if c["primitive"]=="PerspectiveCamera":
                fov,aspect=args[:2]
                if not 0<fov<180 or aspect<=0:raise ValueError("Invalid camera lens")
                tangent=math.tan(math.radians(fov)/2)
                x,y=x/(depth*tangent*aspect),y/(depth*tangent)
            else:
                left,rgt,top,bottom=args[:4]
                if not left<rgt or not bottom<top:raise ValueError("Invalid view volume")
                x,y=(2*x-left-rgt)/(rgt-left),(2*y-top-bottom)/(top-bottom)
            projected.append((x,y))
            heights.append(world[1])
        if any(abs(x)>1 or abs(y)>1 for x,y in projected):
            raise ValueError("Subject may be clipped")
        return min(x for x,_ in projected),max(x for x,_ in projected),min(heights),max(heights)
    first,second=[bounds(m) for m in claims]
    # A generic ground surface can have a thin decorative rim. Never promote
    # such accessories into a subject or accept a third elevated actor.
    foot=min(first[2],second[2])
    height=min(first[3]-first[2],second[3]-second[2])
    for item in (m for m in meshes if m not in claims):
        ys=[corner[1] for corner in corners(item)]
        if max(ys)>foot+0.05*height+1e-6 or max(ys)-min(ys)>0.1*height+1e-6:
            raise ValueError("Unexpected elevated or bulky accessory")
    eps=1e-6
    if first[1]+eps<second[0]:direction="L"
    elif second[1]+eps<first[0]:direction="R"
    else:raise ValueError("Projected subject envelopes overlap")
    if source_roles:
        source_order=[]
        for ref in source_roles["roles"]:
            matches=[m for m in claims if ref["noun"] in colors._shape_words(m)]
            if len(matches)!=1 or not colors._agrees(ref["color"],matches[0]["color"]):
                raise ValueError("Stored source color or geometry has no witness")
            source_order.append(matches[0]["mesh_id"])
        if len(set(source_order))!=2:
            raise ValueError("Stored source duplicates a subject")
        original_direction=direction if source_order[0]==claims[0]["mesh_id"] else ("L" if direction=="R" else "R")
        if _phrase(source_roles["phrase"])[1]!=original_direction:
            raise ValueError("The stored source statement conflicts with the physical layout")
    return direction,claims,(first,second)


def _frame(parsed,program,descriptor=None,*,teacher=False):
    if not isinstance(parsed,dict) or not isinstance(parsed.get("roles"),list) or len(parsed["roles"])!=2:
        return None
    try:
        return _geometry(parsed,program,descriptor,teacher)
    except (AttributeError, KeyError, IndexError, TypeError, ArithmeticError, ValueError):
        return None


def candidate_direction(parsed,program,descriptor=None,*,teacher=False):
    framed=_frame(parsed,program,descriptor,teacher=teacher)
    return framed[0] if framed else None


def supports_target(parsed,program,descriptor):
    if not isinstance(parsed,dict) or not isinstance(parsed.get("phrase"),str) or not isinstance(descriptor,dict):
        return False
    meaning=_phrase(parsed["phrase"])
    return bool(meaning and candidate_direction(parsed,program,descriptor)==meaning[1])


def verify_lesson(prompt, teacher_program, target_program, target_descriptor, nomination):
    """Create a graph-scoped relation rule only when three semantic witnesses agree."""
    parsed=parse_request(prompt)
    if not parsed or nomination not in ("L","R") or not isinstance(target_descriptor,dict):
        return None
    teacher=_frame(parsed,teacher_program,teacher=True)
    target=_frame(parsed,target_program,target_descriptor)
    if not teacher or not target or not (teacher[0] == target[0] == nomination == _phrase(parsed["phrase"])[1]):
        return None
    if [m["geometry"] for m in teacher[1]] != [m["geometry"] for m in target[1]]:
        return None
    return {"schema":SCHEMA, "phrase":parsed["phrase"], "direction":nomination,
            "geometries":sorted(m["geometry"] for m in target[1]),
            "target_program_sha256":sha256(target_program).hexdigest(),
            "proof":{"teacher_program_sha256":sha256(teacher_program).hexdigest(),
                     "teacher_mesh_ids":[m["mesh_id"] for m in teacher[1]],
                     "target_mesh_ids":[m["mesh_id"] for m in target[1]],
                     "teacher_ndc_x":[list(b[:2]) for b in teacher[2]],
                     "target_ndc_x":[list(b[:2]) for b in target[2]]}}


def bind_learned(prompt, target_descriptor, target_program, rule):
    """Apply a verified relation to fresh colored roles with current graph ownership checks."""
    parsed=parse_request(prompt)
    if (not parsed or not isinstance(target_descriptor,dict) or not isinstance(target_program,bytes) or
            not isinstance(rule,dict) or rule.get("schema")!=SCHEMA or
            rule.get("phrase")!=parsed["phrase"] or
            rule.get("target_program_sha256")!=sha256(target_program).hexdigest()):
        return None
    framed=_frame(parsed,target_program,target_descriptor)
    if not framed:return None
    direction,claims,intervals=framed
    if (direction!=rule.get("direction") or _phrase(parsed["phrase"])[1]!=direction or
            sorted(m["geometry"] for m in claims)!=rule.get("geometries")):
        return None
    changes={}
    arguments=[]
    for req,obj in zip(parsed["roles"],claims):
        mid=obj["material_id"]
        original=next(p for p in target_descriptor["ports"] if p["material_id"]==mid)
        rgb=obj["color"] if original["wording"]==[req["color"]] else req["rgb"]
        if rgb!=obj["color"]:changes[mid]=rgb
        arguments.append({"noun":req["noun"],"mesh_id":obj["mesh_id"],"material_id":mid,"rgb":rgb})
    return changes,{"kind":"learned_horizontal_relation","phrase":parsed["phrase"],"direction":direction,
                    "objects":arguments,"verified_ndc_x":[list(b[:2]) for b in intervals]}
