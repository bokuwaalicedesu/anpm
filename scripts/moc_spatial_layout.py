"""3D presentation coordinates for the existing admission graph and its directed edges."""
from collections import defaultdict
from math import cos, radians, sin, tan


DEFAULT_YAW = 38.0
DEFAULT_PITCH = 18.0
SIBLING_SPACING = 2.2
LEVEL_SPACING = 1.65


def scene_rows(scene, node_ids=None):
    """Place producers before their consumers; wrap wide independent levels."""
    ids = set(range(len(scene["nodes"]))) if node_ids is None else set(node_ids)
    incoming = defaultdict(list)
    for edge in scene["edges"]:
        if edge["from"] in ids and edge["to"] in ids:
            incoming[edge["to"]].append(edge["from"])
    levels, rows = {}, defaultdict(list)
    for i in sorted(ids):
        level = 1 + max((levels[j] for j in incoming[i]),default=-1)
        levels[i] = level
        rows[level].append(i)
    return [items[start:start+6] for _,items in sorted(rows.items()) for start in range(0,len(items),6)]


def _operation_rows(record, expanded=True):
    """Assign depth by dependencies and place an operator near its argument nodes."""
    if not expanded:
        return []
    if record.scene:
        rows = scene_rows(record.scene)
        coords = {node:((col-(len(ids)-1)/2)*3.1,(row+2)*LEVEL_SPACING)
                  for row,ids in enumerate(rows) for col,node in enumerate(ids)}
        return [coords[i] for i in range(len(record.program))]
    rows = defaultdict(list)
    levels = []
    arguments = []
    for i in range(record.step_count):
        parents = record.parents(i)
        arguments.append(parents)
        depth = 1 + max((levels[parent] for parent in parents), default=-1)
        levels.append(depth)
        rows[depth].append(i)

    xs = {}
    for depth, indices in rows.items():
        if depth == 0:
            for rank, i in enumerate(indices):
                xs[i] = (rank - (len(indices)-1)/2) * SIBLING_SPACING
            continue
        desired = sorted((sum(xs[parent] for parent in arguments[i]) / len(arguments[i]), i) for i in indices)
        previous = float("-inf")
        for target, i in desired:
            xs[i] = max(previous + SIBLING_SPACING, target)
            previous = xs[i]
        correction = sum(xs[i]-target for target, i in desired) / len(desired)
        for _, i in desired:
            xs[i] -= correction
    return [(xs[i], (levels[i]+2) * LEVEL_SPACING) for i in range(len(levels))]


def _layer_layout(records, visible):
    domains = defaultdict(list)
    for record in records:
        domains["domain:" + record.contract["domain"]].append(record)
    world = {}
    right_bound = 0.0
    slope = tan(radians(DEFAULT_YAW))
    for root, paths in domains.items():
        rows = [_operation_rows(record, f"{record.key}/0" in visible) for record in paths]
        xs = [x for points in rows for x, _ in points] or [0.0]
        spread = max(xs) - min(xs)
        lane_pitch = max(4.0, (spread + 1.8) / slope)
        z_span = (len(paths)-1) * lane_pitch
        center = right_bound - min(xs) + z_span * slope / 2
        world[root] = (center, 0.0, -1.5)
        for lane, (record, points) in enumerate(zip(paths, rows)):
            z = lane * lane_pitch - z_span / 2
            world[record.key] = (center, LEVEL_SPACING, z)
            for i, (x, y) in enumerate(points):
                depth = (i % 3 - 1)*0.48 if record.scene else 0.0
                world[f"{record.key}/{i}"] = (center+x, y, z+depth)
        right_bound += spread + z_span * slope + 4.5
    return world


def layout(projection, focus=None):
    world = _numeric_layout(projection,focus)
    for d in projection.dendrites.values():
        if d.input_ports:
            inputs=[world[k] for k in d.input_ports]
            world[d.sender]=(min(p[0] for p in inputs)-3.5,min(p[1] for p in inputs)-1.2,
                             inputs[0][2]-.4)
    return world


def _numeric_layout(projection, focus=None):
    """Pack related domains together in the home plane; depth still distinguishes pathways."""
    groups = projection.contexts.primary_groups(focus)
    if len(groups) <= 1:
        return _layer_layout(projection.records, projection.nodes)
    origin = (0, 0, 0)
    home = _angles(DEFAULT_YAW, DEFAULT_PITCH)
    cy, sy, cp, sp = home
    def translate(points, dx, dy):
        # Translate in the home plane while preserving depth and local edge lengths.
        tx, ty, tz = cy*dx - sy*sp*dy, cp*dy, sy*dx + cy*sp*dy
        return {key: (a+tx, b+ty, c+tz) for key,(a,b,c) in points.items()}

    packs = []
    for records in groups.values():
        domains = defaultdict(list)
        for record in records:
            domains[record.contract["domain"]].append(record)
        layer = {}
        cursor = 0.0
        for domain, domain_records in domains.items():
            local = _layer_layout(domain_records, projection.nodes)
            points = [_rotate(p, origin, home) for p in local.values()]
            xs, ys, _ = zip(*points)
            root_x, root_y, _ = _rotate(local["domain:"+domain],origin,home)
            width = max(max(xs)-min(xs), len(domain)*.62, 5.5)
            layer.update(translate(local,cursor + width/2 - root_x, -root_y))
            cursor += width + 2.8
        points = [_rotate(p, origin, home) for p in layer.values()]
        xs, ys, _ = zip(*points)
        packs.append((layer, min(xs), min(ys), max(11, max(xs)-min(xs)), max(4, max(ys)-min(ys))))
    # Pair neighboring contexts in overview rows, leaving room for their title and
    # concept labels at the initial camera scale. Keep the same layout during orbit.
    world = {}
    y = 0.0
    for start in range(0,len(packs),2):
        row = packs[start:start+2]
        x = 0.0
        for local, left, top, width, height in row:
            world.update(translate(local,x-left,y-top))
            x += width + 7.0
        y += max(p[4] for p in row) + 8.0
    return world


def _angles(yaw, pitch):
    yaw, pitch = radians(yaw), radians(pitch)
    return cos(yaw), sin(yaw), cos(pitch), sin(pitch)


def _rotate(point, center, angles):
    x, y, z = (coord-offset for coord, offset in zip(point, center))
    cy, sy, cp, sp = angles
    depth = cy*z - sy*x
    return cy*x + sy*z, cp*y + sp*depth, cp*depth - sp*y


class Camera:
    """Orthographic orbit camera. Angles are degrees, pan is in screen pixels.

    The home framing sets a fixed magnification for a given world and viewport.
    Dragging the camera rotates around the same center without changing zoom.
    Positive Z points toward the viewer at zero rotation; larger returned depth
    indicates a nearer point. Canvas coordinates increase downward.
    """

    def __init__(self, world, width, height, *, yaw=DEFAULT_YAW, pitch=DEFAULT_PITCH,
                 zoom=1.0, pan=(0.0, 0.0), padding=(66.0, 46.0)):
        self._angles = _angles(yaw, pitch)
        self._origin = (width/2 + pan[0], height/2 + pan[1])
        points = world.values()
        if not world:
            self.center = (0.0, 0.0, 0.0)
            self.scale = zoom
            return
        self.center = tuple((min(axis) + max(axis))/2 for axis in zip(*points))
        home = _angles(DEFAULT_YAW, DEFAULT_PITCH)
        radius_x, radius_y = 1.0, 1.0
        for point in points:
            x, y, _ = _rotate(point, self.center, home)
            radius_x = max(radius_x, abs(x))
            radius_y = max(radius_y, abs(y))
        # Keep a valid projection while Tk is negotiating an initially tiny canvas.
        inner_w = max(1.0, width/2 - min(padding[0], width/4))
        inner_h = max(1.0, height/2 - min(padding[1], height/4))
        self.scale = min(inner_w / radius_x, inner_h / radius_y) * zoom

    def project(self, point):
        """Return screen X, screen Y and camera-space depth for any world point."""
        x, y, depth = _rotate(point, self.center, self._angles)
        return (self._origin[0] + self.scale*x, self._origin[1] + self.scale*y, depth)
