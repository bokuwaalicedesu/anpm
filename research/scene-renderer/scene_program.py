"""Compile a bounded subset of a teacher's static Three.js module to a typed DAG.

The parser reads source as data. Only the operations in the versioned vocabulary
below can be emitted. No teacher-provided source fragment is copied into JS.
"""
from __future__ import annotations

import json
import math
import re
import struct
import subprocess
from pathlib import Path
from typing import NamedTuple
from zlib import crc32


class UnsupportedScene(ValueError):
    """The source or packed graph cannot be faithfully represented."""


BASE = Path(__file__).resolve().parent
MAGIC = b"ASG\x01"
MAX_NODES = 1200
MAX_BYTES = 96 * 1024
IDENTIFIER = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]{0,47}\Z")

# Numbering and option ordering belong to the on-disk format.
GEOMETRIES = ("PlaneGeometry", "BoxGeometry", "SphereGeometry", "TorusGeometry",
              "CylinderGeometry", "ConeGeometry", "DodecahedronGeometry", "CircleGeometry")
MATERIALS = ("MeshStandardMaterial", "MeshBasicMaterial", "MeshLambertMaterial",
             "MeshPhongMaterial")
CAMERAS = ("PerspectiveCamera", "OrthographicCamera")
LIGHTS = ("DirectionalLight", "HemisphereLight", "PointLight", "AmbientLight")
OBJECTS = ("Scene", "Group", "Mesh") + CAMERAS + LIGHTS
BASE_CONSTRUCTORS = OBJECTS + GEOMETRIES + MATERIALS + ("Color", "Fog")
# Append wire opcodes so existing ASG1 checkpoints decode identically.
GEOMETRIES += ("OctahedronGeometry",)
CONSTRUCTORS = BASE_CONSTRUCTORS + ("OctahedronGeometry",)
MUTATIONS = ("add", "lookAt", "position.set", "rotation.set", "scale.set",
             "shadow.mapSize.set", "background", "fog", "castShadow", "receiveShadow",
             "position.x", "position.y", "position.z", "rotation.x", "rotation.y", "rotation.z",
             "scale.x", "scale.y", "scale.z", "shadow.camera.near", "shadow.camera.far",
             "shadow.camera.left", "shadow.camera.right", "shadow.camera.top",
             "shadow.camera.bottom", "shadow.bias")
METHODS = MUTATIONS[:6]
OPS = BASE_CONSTRUCTORS + MUTATIONS + ("output", "OctahedronGeometry")
OPTIONS = ("color", "roughness", "metalness", "emissive", "emissiveIntensity",
           "transparent", "opacity", "wireframe", "shininess", "specular", "flatShading")
COLORS = {"color", "emissive", "specular"}
BOOLS = {"transparent", "wireframe", "flatShading"}


class Ref(NamedTuple):
    id: int


class Node(NamedTuple):
    op: str
    args: list
    label: str = ""


def require(condition, reason):
    if not condition:
        raise UnsupportedScene(reason)


def number(value):
    return type(value) in (float, int) and math.isfinite(value) and abs(value) <= 2**53 - 1


def rgb(value):
    return number(value) and int(value) == value and 0 <= value <= 0xFFFFFF


def _kind(op):
    for group, key in ((GEOMETRIES, "geometry"), (MATERIALS, "material"),
                       (CAMERAS, "camera"), (LIGHTS, "light")):
        if op in group:
            return key
    return {"Mesh": "mesh", "Group": "group", "Scene": "scene", "Color": "color",
            "Fog": "fog", "output": "output"}.get(op, "mutation")


def _geometry_cost(op, args):
    # Vertices/triangles scale with segment arguments. Bounds precede JS emission.
    sizes = {"PlaneGeometry": (4, (2, 3)), "BoxGeometry": (6, (3, 4, 5)),
             "SphereGeometry": (7, (1, 2)), "TorusGeometry": (5, (2, 3)),
             "CylinderGeometry": (5, (3, 4)), "ConeGeometry": (4, (2, 3)),
             "DodecahedronGeometry": (2, ()), "OctahedronGeometry": (2, ()), "CircleGeometry": (4, (1,))}
    max_args, segments = sizes[op]
    require(len(args) <= max_args and all(number(v) and abs(v) <= 1e6 for v in args),
            "unsupported geometry arguments")
    if op in ("DodecahedronGeometry", "OctahedronGeometry"):
        detail = args[1] if len(args) >= 2 else 0
        require(detail in (0, 1, 2, 3), "detail budget")
        return 100 * (1 + detail) ** 2
    divisions = []
    for index in segments:
        value = args[index] if index < len(args) else (48 if op in ("SphereGeometry", "TorusGeometry") else 8)
        require(1 <= value <= 256 and int(value) == value, "segment budget")
        divisions.append(max(3, int(value)))
    if op == "BoxGeometry":
        a, b, c = divisions
        return 4 * (a*b + b*c + c*a)
    return 4 * math.prod(divisions)


def _validate(nodes):
    require(0 < len(nodes) <= MAX_NODES and nodes[-1].op == "output", "missing scene output")
    parents = {}
    triangles = 0

    for i, node in enumerate(nodes):
        op, args, label = node
        def target(v, types):
            return isinstance(v, Ref) and 0 <= v.id < i and nodes[v.id].op in types
        require(op in OPS and (not label or IDENTIFIER.fullmatch(label)), "invalid scene instruction")
        require(not label or op in CONSTRUCTORS, "invalid node label")
        if op in GEOMETRIES:
            triangles += _geometry_cost(op, args)
        elif op in MATERIALS:
            require(len(args) <= 1 and (not args or type(args[0]) is dict), "material options")
            standard = {"roughness", "metalness", "emissive", "emissiveIntensity"}
            allowed = {"color", "transparent", "opacity", "wireframe"}
            if op == "MeshStandardMaterial":
                allowed |= standard | {"flatShading"}
            if op in ("MeshLambertMaterial", "MeshPhongMaterial"):
                allowed |= {"emissive", "emissiveIntensity", "flatShading"}
            if op == "MeshPhongMaterial":
                allowed |= {"specular", "shininess"}
            for k, v in (args[0] if args else {}).items():
                require(k in allowed, "unsupported material option")
                require((rgb(v) if k in COLORS else type(v) is bool if k in BOOLS else number(v)),
                        "invalid material option value")
        elif op in ("Scene", "Group"):
            require(not args, "unexpected constructor parameters")
        elif op == "Mesh":
            require(len(args) == 2 and target(args[0], GEOMETRIES) and target(args[1], MATERIALS),
                    "mesh needs explicit geometry and material")
        elif op == "Color":
            require(len(args) == 1 and rgb(args[0]), "expected numerical color")
        elif op == "Fog":
            require(len(args) == 3 and rgb(args[0]) and all(map(number, args[1:])), "invalid fog")
        elif op in CAMERAS:
            require(len(args) == (4 if op == "PerspectiveCamera" else 6) and all(map(number, args)),
                    "invalid camera")
        elif op in LIGHTS:
            limit = {"DirectionalLight":2,"PointLight":4,"HemisphereLight":3,"AmbientLight":2}[op]
            color_count = 2 if op == "HemisphereLight" else 1
            require(len(args) <= limit and all(map(rgb, args[:color_count])) and
                    all(map(number, args[color_count:])), "invalid light")
        elif op == "output":
            require(i == len(nodes)-1 and len(args) == 2 and target(args[0], ("Scene",))
                    and target(args[1], CAMERAS), "invalid output references")
        else:
            require(args and target(args[0], OBJECTS), "mutation requires a Three object")
            owner, values = args[0].id, args[1:]
            owner_op = nodes[owner].op
            if op == "add":
                require(owner_op in ("Scene", "Group") and 0 < len(values) <= 32 and
                        all(target(x, OBJECTS[1:]) for x in values), "invalid scene children")
                for child in values:
                    require(child.id not in parents, "reparenting is unsupported")
                    pid = owner
                    while pid in parents and pid != child.id:
                        pid = parents[pid]
                    require(pid != child.id, "scene graph cycle")
                    parents[child.id] = owner
            elif op in ("background", "fog"):
                ty = ("Color",) if op == "background" else ("Fog",)
                require(owner_op == "Scene" and len(values) == 1 and target(values[0], ty),
                        "invalid scene property")
            elif op in ("castShadow", "receiveShadow"):
                require(len(values) == 1 and type(values[0]) is bool, "invalid shadow flag")
            elif op.startswith("shadow."):
                require(owner_op == "DirectionalLight", "unsupported shadow light")
                if op == "shadow.mapSize.set":
                    require(len(values) == 2 and all(number(x) and x == int(x) and 1 <= x <= 2048
                                                     for x in values), "shadow map budget")
                else:
                    require(len(values) == 1 and number(values[0]), "invalid shadow setting")
            else:
                n = 3 if op in METHODS else 1
                require(len(values) == n and all(map(number, values)), "invalid vector property")
        require(triangles <= 400_000, "combined geometry budget")
    return parents


def _identifier(ast):
    require(ast and ast["type"] == "Identifier" and IDENTIFIER.fullmatch(ast["name"]),
            "identifier required")
    return ast["name"]


def _path(expr):
    if expr["type"] == "Identifier":
        return [_identifier(expr)]
    require(expr["type"] == "MemberExpression" and not expr.get("computed")
            and not expr.get("optional"), "unsupported member access")
    return _path(expr["object"]) + [_identifier(expr["property"])]


class _Compiler:
    def __init__(self):
        self.env = {}
        self.nodes = []
        self.steps = 0
        # Helpers exist only while lowering. The wire format keeps the same
        # numerical instructions and never stores executable teacher source.
        self.helpers = {}
        self.calls = []

    def add(self, op, args):
        require(len(self.nodes) < MAX_NODES, "node budget exceeded")
        self.nodes.append(Node(op, args))
        return Ref(len(self.nodes)-1)

    def expr(self, ast):
        self.steps += 1
        require(self.steps <= 25_000, "expression budget")
        k = ast["type"]
        if k == "Identifier":
            name = _identifier(ast)
            require(name in self.env, "unbound identifier")
            return self.env[name]
        if k == "Literal":
            value = ast["value"]
            require(number(value) or type(value) is bool, "only finite scalar literals")
            return value
        if k == "ArrayExpression":
            require(len(ast["elements"]) <= 64, "array size limit")
            require(all(ast["elements"]), "sparse arrays are unsupported")
            vals = [self.expr(x) for x in ast["elements"]]
            require(all(number(v) or (type(v) is dict and all(map(number, v.values()))) for v in vals)
                    or all(type(row) is list and 1 <= len(row) <= 12 and all(map(number, row))
                           for row in vals), "expected scalar values, flat records, or numeric coordinate rows")
            return vals
        if k == "ObjectExpression":
            require(len(ast["properties"]) <= 24, "record field limit")
            result = {}
            for prop in ast["properties"]:
                require(prop["type"] == "Property" and prop["kind"] == "init" and
                        not prop["computed"] and not prop["method"], "unsupported object property")
                field = prop["key"]
                key = field.get("value") if field["type"] == "Literal" else _identifier(field)
                require(isinstance(key, str) and IDENTIFIER.fullmatch(key) and key not in result and
                        key not in ("__proto__", "prototype", "constructor"), "unsupported or repeated field")
                result[key] = self.expr(prop["value"])
            return result
        if k == "MemberExpression":
            if ast.get("computed"):
                seq, ix = self.expr(ast["object"]), self.expr(ast["property"])
                require(type(seq) is list and number(ix) and ix == int(ix) and 0 <= ix < len(seq),
                        "invalid index")
                return seq[int(ix)]
            path = _path(ast)
            if path == ["Math", "PI"]:
                return math.pi
            if len(path) == 2:
                obj = self.env.get(path[0])
                if type(obj) is dict and path[1] in obj:
                    value = obj[path[1]]
                    require(number(value), "only numeric local record fields")
                    return value
            raise UnsupportedScene("unsupported observed property")
        if k == "ConditionalExpression":
            condition = self.expr(ast["test"])
            require(number(condition) or type(condition) is bool, "expected a scalar condition")
            return self.expr(ast["consequent"] if condition else ast["alternate"])
        if k == "CallExpression" and not ast.get("optional"):
            if ast["callee"]["type"] == "Identifier":
                return self.call_helper(ast, needs_value=True)
            receiver, *operation = _path(ast["callee"])
            if receiver == "Math" and operation == ["random"]:
                raise UnsupportedScene("Random scene choices cannot reproduce a fixed numerical graph")
            source = self.env.get(receiver)
            if (operation == ["clone"] and not ast["arguments"] and isinstance(source, Ref)
                    and self.nodes[source.id].op == "Mesh"):
                # In this vocabulary a mesh has no children. Three's clone shares
                # its geometry/material and copies the local transform and flags.
                end = len(self.nodes)
                clone = self.add("Mesh", list(self.nodes[source.id].args))
                for index in range(source.id + 1, end):
                    op, args, _ = self.nodes[index]
                    if op in MUTATIONS and args[0] == source:
                        require(op not in ("add", "lookAt"), "unsupported cloned mesh state")
                        self.add(op, [clone, *args[1:]])
                return clone
            raise UnsupportedScene("unsupported scene call")
        if k == "NewExpression":
            path = _path(ast["callee"])
            require(len(path) == 2 and path[0] == "THREE" and path[1] in CONSTRUCTORS,
                    "unsupported Three constructor")
            return self.add(path[1], [self.expr(x) for x in ast["arguments"]])
        if k == "UnaryExpression":
            value = self.expr(ast["argument"])
            require(number(value) and ast["operator"] in ("+", "-"), "unsupported unary expression")
            return value if ast["operator"] == "+" else -float(value)
        if k == "BinaryExpression":
            lhs, rhs = self.expr(ast["left"]), self.expr(ast["right"])
            require(number(lhs) and number(rhs), "expected arithmetic inputs")
            a, b, op = float(lhs), float(rhs), ast["operator"]
            if op == "===": return a == b
            if op == ">": return a > b
            if op == "+": value = a + b
            elif op == "-": value = a - b
            elif op == "*": value = a * b
            elif op == "/" and b: value = a / b
            elif op == "%" and b: value = math.fmod(a, b)
            else: raise UnsupportedScene("unsupported arithmetic")
            require(number(value), "numeric range exceeded")
            return value
        raise UnsupportedScene("unsupported expression: " + k)

    def declare_helper(self, fn, name):
        require(name not in self.env and name not in self.helpers and name not in ("THREE", "Math"),
                "shadowed helper")
        require(not fn.get("async") and not fn.get("generator") and len(fn["params"]) <= 12,
                "unsupported helper signature")
        params = [_identifier(p) for p in fn["params"]]
        require(len(set(params)) == len(params) and
                all(p not in ("THREE", "Math", name) for p in params), "invalid helper parameters")
        self.helpers[name] = (params, fn["body"], self.env)

    def call_helper(self, call, *, needs_value):
        name = _identifier(call["callee"])
        require(name in self.helpers and name not in self.env and name not in self.calls and
                len(self.calls) < 8, "unsupported or recursive helper call")
        params, body, lexical = self.helpers[name]
        require(len(call["arguments"]) == len(params), "helper argument count")
        values = [self.expr(arg) for arg in call["arguments"]]
        self.steps += 1
        require(self.steps <= 25_000, "helper evaluation budget")
        caller = self.env
        self.env = dict(lexical)
        self.env.update(zip(params, values))
        self.calls.append(name)
        try:
            stmts = body["body"]
            tail_return = bool(stmts and stmts[-1]["type"] == "ReturnStatement")
            for stmt in stmts[:-1] if tail_return else stmts:
                self.statement(stmt)
            if tail_return and stmts[-1].get("argument") is not None:
                return self.expr(stmts[-1]["argument"])
            require(not needs_value, "helper returned no value")
        finally:
            self.calls.pop()
            self.env = caller

    def loop(self, names, rows, body):
        require(body["type"] == "BlockStatement" and 0 < len(rows) <= 64 and
                len(set(names)) == len(names) and
                all(name not in ("THREE", "Math") and name not in self.helpers for name in names),
                "loop limit or binding")
        # Each iteration has its own block scope. A local may shadow an
        # outer const (e.g. "rock"); reading it before declaration must fail.
        declared = {_identifier(decl["id"]) for stmt in body["body"] if stmt["type"] == "VariableDeclaration"
                    for decl in stmt["declarations"]}
        require(not declared.intersection(names), "shadowed loop variable")
        outer = self.env
        base = {key: value for key, value in outer.items() if key not in declared}
        try:
            for row in rows:
                self.steps += 1
                require(self.steps <= 25_000, "loop evaluation budget")
                self.env = dict(base)
                self.env.update(zip(names, row))
                for item in body["body"]:
                    self.statement(item)
        finally:
            self.env = outer

    def statement(self, ast):
        k = ast["type"]
        if k == "VariableDeclaration" and ast["kind"] in ("const", "let"):
            for decl in ast["declarations"]:
                name = _identifier(decl["id"])
                require(name not in self.env and name not in self.helpers and name not in ("THREE", "Math"), "shadowed binding")
                before = len(self.nodes)
                value = self.expr(decl["init"])
                self.env[name] = value
                if isinstance(value, Ref) and value.id >= before:
                    self.nodes[value.id] = self.nodes[value.id]._replace(label=name)
            return
        if k == "ForOfStatement":
            left = ast["left"]
            require(not ast.get("await") and left["type"] == "VariableDeclaration" and
                    left["kind"] in ("const", "let") and len(left["declarations"]) == 1,
                    "expected bounded for-of binding")
            decl = left["declarations"][0]
            require(decl.get("init") is None, "unsupported for-of declaration")
            values = self.expr(ast["right"])
            require(type(values) is list, "for-of requires a constant array")
            self.loop([_identifier(decl["id"])], [(v,) for v in values], ast["body"])
            return
        if k == "ForStatement":
            init, test, update = ast["init"], ast["test"], ast["update"]
            require(init["type"] == "VariableDeclaration" and init["kind"] == "let" and
                    len(init["declarations"]) == 1 and test["type"] == "BinaryExpression" and
                    test["operator"] in ("<", "<=") and update["type"] == "UpdateExpression" and
                    update["operator"] == "++" and ast["body"]["type"] == "BlockStatement",
                    "only statically bounded ascending loops")
            name = _identifier(init["declarations"][0]["id"])
            require(_identifier(test["left"]) == name == _identifier(update["argument"])
                    and name not in self.env and name not in ("THREE", "Math"), "loop binding")
            start, stop = self.expr(init["declarations"][0]["init"]), self.expr(test["right"])
            require(number(start) and number(stop) and int(start)==start and int(stop)==stop,
                    "integer loop bound")
            limit = int(stop) + (test["operator"] == "<=")
            values = range(int(start), limit)
            require(0 < len(values) <= 64, "loop limit or binding")
            self.loop([name], [(v,) for v in values], ast["body"])
            return
        require(k == "ExpressionStatement", "unsupported statement: " + k)
        expr = ast["expression"]
        if expr["type"] == "AssignmentExpression" and expr["operator"] == "=":
            receiver, *path = _path(expr["left"])
            operation = ".".join(path)
            require(operation in MUTATIONS and operation not in METHODS, "unsupported assignment")
            args = [self.expr(expr["right"])]
        elif expr["type"] == "CallExpression" and not expr.get("optional"):
            if expr["callee"]["type"] == "Identifier":
                self.call_helper(expr, needs_value=False)
                return
            receiver, *path = _path(expr["callee"])
            operation = ".".join(path)
            if operation == "forEach":
                # Lower a literal table row and its optional index. No JS callback
                # is executed or persisted, and nested bodies share the step budget.
                rows = self.env.get(receiver)
                require(type(rows) is list and len(expr["arguments"]) == 1, "constant table required")
                fn = expr["arguments"][0]
                require(fn["type"] == "ArrowFunctionExpression" and not fn.get("async") and
                        1 <= len(fn["params"]) <= 2, "bounded row callback required")
                pattern = fn["params"][0]
                require(pattern["type"] == "ArrayPattern" and 1 <= len(pattern["elements"]) <= 12,
                        "coordinate row binding required")
                names = [_identifier(part) for part in pattern["elements"]]
                require(all(type(row) is list and len(row) == len(names) and all(map(number, row))
                            for row in rows), "coordinate row arity or type")
                if len(fn["params"]) == 2:
                    names.append(_identifier(fn["params"][1]))
                    rows = [[*row, index] for index, row in enumerate(rows)]
                self.loop(names, rows, fn["body"])
                return
            args = [self.expr(x) for x in expr["arguments"]]
            if operation == "scale.setScalar":
                require(len(args) == 1 and number(args[0]), "scalar scale requires one number")
                operation, args = "scale.set", args * 3
            require(operation in METHODS, "unsupported method")
        else:
            raise UnsupportedScene("unsupported mutation")
        owner = self.env.get(receiver)
        require(isinstance(owner, Ref), "unbound object")
        self.add(operation, [owner] + args)

    def module(self, program):
        body = program["body"]
        require(len(body)==1 and body[0]["type"]=="ExportNamedDeclaration",
                "module must export a single scene function")
        fn = body[0]["declaration"]
        require(fn["type"] == "FunctionDeclaration" and _identifier(fn["id"]) == "createScene" and
                not fn["async"] and not fn["generator"] and
                [_identifier(x) for x in fn["params"]] == ["THREE"], "scene function contract")
        statements = fn["body"]["body"]
        require(statements and statements[-1]["type"] == "ReturnStatement", "missing return")
        for item in statements[:-1]:
            if item["type"] == "FunctionDeclaration":
                self.declare_helper(item, _identifier(item["id"]))
        for item in statements[:-1]:
            if item["type"] != "FunctionDeclaration":
                self.statement(item)
        result = statements[-1]["argument"]
        require(result["type"] == "ObjectExpression" and len(result["properties"])==2,
                "expected {scene,camera}")
        outputs = {}
        for prop in result["properties"]:
            require(prop["type"]=="Property" and prop["kind"]=="init" and not prop["computed"]
                    and not prop["method"], "invalid output property")
            outputs[_identifier(prop["key"])] = self.expr(prop["value"])
        require(set(outputs) == {"scene","camera"}, "invalid output keys")
        self.add("output", [outputs["scene"], outputs["camera"]])
        _validate(self.nodes)
        return self.nodes


def _pack_value(value):
    if isinstance(value, Ref):
        return b"\x00" + struct.pack("<H", value.id)
    if type(value) is bool:
        return bytes([1 + value])
    if number(value):
        # Negative zero affects some graphics arithmetic; preserve its sign bit.
        if int(value) == value and not (value == 0 and math.copysign(1, value) < 0):
            if 0 <= value <= 255:
                return bytes((3, int(value)))
            if -2**31 <= value < 2**31:
                return b"\x04" + struct.pack("<i", int(value))
        return b"\x05" + struct.pack("<d", value)
    require(type(value) is dict, "invalid graph parameter")
    data = bytearray((6, len(value)))
    for key, val in value.items():
        data.append(OPTIONS.index(key))
        data += _pack_value(val)
    return data


def _pack(nodes):
    data = bytearray(MAGIC + struct.pack("<H", len(nodes)))
    for op, args, label in nodes:
        raw = label.encode("ascii")
        data.extend((OPS.index(op), len(args), len(raw)))
        data.extend(raw)
        for v in args:
            data += _pack_value(v)
    require(len(data) + 4 <= MAX_BYTES, "packed graph size limit")
    return bytes(data + struct.pack("<I", crc32(data)))


class _Reader:
    def __init__(self, raw):
        self.raw, self.offset = raw, 0

    def take(self, count):
        end = self.offset + count
        require(end <= len(self.raw), "truncated scene graph")
        value = self.raw[self.offset:end]
        self.offset = end
        return value

    def scalar(self, fmt):
        return struct.unpack(fmt, self.take(struct.calcsize(fmt)))[0]

    def value(self, in_map=False):
        kind = self.take(1)[0]
        if kind == 0: return Ref(self.scalar("<H"))
        if kind in (1, 2): return kind == 2
        if kind == 3: return self.scalar("<B")
        if kind == 4: return self.scalar("<i")
        if kind == 5: return self.scalar("<d")
        require(kind == 6 and not in_map, "invalid parameter encoding")
        num = self.scalar("<B")
        require(num <= len(OPTIONS), "material option limit")
        out = {}
        for _ in range(num):
            key = self.scalar("<B")
            require(key < len(OPTIONS) and OPTIONS[key] not in out, "invalid material option ID")
            out[OPTIONS[key]] = self.value(True)
        return out


def _unpack(program):
    require(isinstance(program, bytes) and 10 <= len(program) <= MAX_BYTES, "invalid graph size")
    require(program[:4] == MAGIC and crc32(program[:-4]) == struct.unpack("<I", program[-4:])[0],
            "invalid graph header or checksum")
    reader = _Reader(program[4:-4])
    count = reader.scalar("<H")
    require(0 < count <= MAX_NODES, "invalid graph count")
    nodes = []
    for _ in range(count):
        opcode, argc, name_len = reader.take(3)
        require(opcode < len(OPS) and argc <= 33 and name_len <= 48, "invalid record header")
        try:
            label = reader.take(name_len).decode("ascii")
        except UnicodeDecodeError as exc:
            raise UnsupportedScene("invalid label") from exc
        nodes.append(Node(OPS[opcode], [reader.value() for _ in range(argc)], label))
    require(reader.offset == len(reader.raw), "unexpected packed data")
    parents = _validate(nodes)
    return nodes, parents


def compile_scene(source: str) -> bytes:
    """Statically lower the supplied module, or abstain on unsupported semantics."""
    require(isinstance(source, str) and 0 < len(source.encode("utf-8")) <= 32768, "source size limit")
    try:
        result = subprocess.run([str(BASE / ".toolchain/node/bin/node"), "--max-old-space-size=96",
                                 str(BASE / "parse_scene.mjs")], input=source.encode("utf-8"),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5,
                                cwd=BASE, check=False)
        require(result.returncode == 0 and len(result.stdout) <= 2*1024*1024, "source parser rejected module")
        return _pack(_Compiler().module(json.loads(result.stdout)))
    except (OSError, subprocess.TimeoutExpired, RecursionError, KeyError, TypeError,
            IndexError, OverflowError) as exc:
        raise UnsupportedScene("unsupported, malformed or over-budget source") from exc


def _materials(nodes, parents):
    root = nodes[-1].args[0].id
    rows = []
    for mesh_id, node in enumerate(nodes):
        if node.op != "Mesh":
            continue
        parent = mesh_id
        while parent in parents:
            parent = parents[parent]
        if parent != root:
            continue
        geom_id, mat_id = (arg.id for arg in node.args)
        mat = nodes[mat_id]
        options = mat.args[0] if mat.args else {}
        rows.append({"object": node.label, "geometry": nodes[geom_id].op, "mesh_id": mesh_id,
                     "material_id": mat_id, "material": mat.op,
                     "color": int(options.get("color", 0xffffff))})
    return rows


def material_meshes(program: bytes) -> list[dict]:
    """One row per mesh reachable from the returned scene; shared material IDs repeat."""
    return _materials(*_unpack(program))


def inspect_scene(program: bytes) -> dict:
    """Decode operation records and dependencies for the viewer and experiment trace."""
    nodes, parents = _unpack(program)
    edges = []
    latest = {}
    def edge(src, dst, role):
        edges.append({"from": src, "to": dst, "role": role})
    for i, node in enumerate(nodes):
        op = node.op
        for j, arg in enumerate(node.args):
            if not isinstance(arg, Ref):
                continue
            if op == "Mesh": role = ("geometry","material")[j]
            elif op == "output": role = ("scene","camera")[j]
            elif op == "add": role = "parent" if j == 0 else "child"
            elif op in MUTATIONS: role = "receiver" if j == 0 else "value"
            else: role = "operand"
            edge(arg.id, i, role)
            if arg.id in latest:
                edge(latest[arg.id], i, "prior_state")
        if op in MUTATIONS:
            latest[node.args[0].id] = i
    # An object can still change after scene.add(object). Attach that terminal
    # state to the output if the ordinary construction/attachment edges miss it.
    required = {len(nodes)-1}
    upstream = {}
    for e in edges:
        upstream.setdefault(e["to"], []).append(e["from"])
    def visit(i):
        pending = [i]
        while pending:
            child = pending.pop()
            for src in upstream.get(child, ()):
                if src not in required:
                    required.add(src)
                    pending.append(src)
    output = len(nodes)-1
    visit(output)
    root, camera = (r.id for r in nodes[-1].args)
    for obj, last in sorted(latest.items(), key=lambda kv: -kv[1]):
        if last in required:
            continue
        ancestor = obj
        while ancestor in parents:
            ancestor = parents[ancestor]
        if ancestor == root or obj == camera:
            edge(last, output, "final_object_state")
            required.add(last)
            visit(last)
    return {"format": "ASG1", "bytes": len(program),
            "nodes": [{"id": i, "kind": _kind(n.op), "primitive": n.op, "label": n.label,
                       "inputs": [{"ref": v.id} if isinstance(v,Ref) else v for v in n.args]}
                      for i,n in enumerate(nodes)],
            "edges": edges, "ports": _materials(nodes, parents)}


def _value_js(value):
    if isinstance(value, Ref):
        return f"n{value.id}"
    return json.dumps(value, allow_nan=False, separators=(",", ":"))


def emit_scene(program: bytes, overrides: dict[int,int] | None = None) -> str:
    """Execute the DAG as a deterministic renderer input with optional bound RGB values."""
    nodes, parents = _unpack(program)
    ports = {row["material_id"] for row in _materials(nodes, parents)}
    require(overrides is None or type(overrides) is dict, "material port map required")
    overrides = {} if overrides is None else overrides
    require(all(type(i) is int and i in ports and type(v) is int and rgb(v)
                for i,v in overrides.items()), "invalid color or unreachable material port")
    lines = ["export function createScene(THREE) {"]
    for i, node in enumerate(nodes):
        op, args, _ = node
        if i in overrides:
            args = [dict(args[0] if args else {}, color=overrides[i])]
        vals = [_value_js(v) for v in args]
        if op in CONSTRUCTORS:
            line = f"const n{i}=new THREE.{op}({','.join(vals)});"
        elif op == "output":
            line = f"return {{scene:{vals[0]},camera:{vals[1]}}};"
        elif op in METHODS:
            line = f"{vals[0]}.{op}({','.join(vals[1:])});"
        else:
            line = f"{vals[0]}.{op}={vals[1]};"
        lines.append("  " + line)
    return "\n".join(lines + ["}", ""])
