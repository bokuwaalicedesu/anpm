"""Draw a projected pathway graph in the native Tk canvas."""

from collections import Counter, defaultdict
from functools import lru_cache
from math import ceil, floor, hypot

from desktop_style import FONT
from moc_context_layers import COLORS, definition


SCENE_BG = "#122720"
CONCEPT = "#85e2b0"
PATH_COLORS = ("#79b8f1", "#e4ac77", "#bb9ae6", "#7bccc6", "#df9cad")
AMBER = "#efc578"


@lru_cache(maxsize=180)
def mix(a, b, fraction):
    left = [int(a[i : i + 2], 16) for i in (1, 3, 5)]
    right = [int(b[i : i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * fraction) for x, y in zip(left, right))


def footprint_grid(canvas, world, camera):
    minimum = [min(p[i] for p in world.values()) for i in range(3)]
    maximum = [max(p[i] for p in world.values()) for i in range(3)]
    y = maximum[1] + 0.8
    x0, x1 = minimum[0] - 1.6, maximum[0] + 1.6
    z0, z1 = minimum[2] - 1.9, maximum[2] + 1.9
    step = max(1, ceil(max(x1 - x0, z1 - z0) / 18))

    def line(a, b):
        canvas.create_line(*camera.project(a)[:2], *camera.project(b)[:2], fill="#213b33")

    for x in range(ceil(x0 / step), floor(x1 / step) + 1):
        line((x * step, y, z0), (x * step, y, z1))
    for z in range(ceil(z0 / step), floor(z1 / step) + 1):
        line((x0, y, z * step), (x1, y, z * step))


def pathway_planes(canvas, projection, world, camera, colors):
    planes = []
    for record in projection.records:
        coords = [world[record.key], *(world[k] for i in range(record.step_count) if (k:=f"{record.key}/{i}") in world)]
        left = min(p[0] for p in coords) - 0.65
        right = max(p[0] for p in coords) + 0.65
        top = min(p[1] for p in coords) - 0.38
        bottom = max(p[1] for p in coords) + 0.4
        z = coords[0][2]
        corners = [
            camera.project((x, y, z))
            for x, y in ((left, top), (right, top), (right, bottom), (left, bottom))
        ]
        planes.append((sum(p[2] for p in corners), corners, colors[record.key]))
    # Transparent interiors allow back layers and their links to stay visible.
    for _, corners, color in sorted(planes, key=lambda plane: plane[0]):
        xy = [v for p in corners + corners[:1] for v in p[:2]]
        canvas.create_line(*xy, fill=mix(SCENE_BG, color, 0.19), width=1)


def _draw_edges(canvas, graph, points, world, camera, radii, colors, selected, hidden, lit, active_key, selected_link, selected_edge, transfers, occupied):
    edges = sorted(enumerate(graph.edges),
                   key=lambda item: points[item[1][0]][2] + points[item[1][1]][2])
    multiplicity = Counter((a, b) for a, b, _ in graph.edges)
    remaining = multiplicity.copy()
    for ordinal, (a, b, relation) in edges:
        if a in hidden or b in hidden:
            continue
        ax, ay, _ = points[a]
        bx, by, _ = points[b]
        target = graph.nodes[b]
        paint = colors[target.record.key]
        link = graph.edge_links.get((a,b,relation))
        call = link is not None
        carried = call and link.key in transfers
        chosen = (a, b, relation) == selected_edge or (call and link.key == selected_link)
        kind = graph.decoded_edges.get((a, b, relation), {}).get("kind")
        if kind == "control":
            paint = "#c7a6bf"
        elif kind == "shared":
            paint = "#d18af2"
        if call:
            paint = "#e4a1ff"
        if chosen or carried or (not call and a in lit and b in lit):
            paint = "#95edbc"
        emphasis = chosen or carried or selected in (a, b) or b == active_key
        typed_wire = bool(kind)
        operand = relation.startswith("Operand") or typed_wire
        weight = 0.89 if emphasis or call or kind == "shared" else 0.69 if operand else 0.49
        ax3, ay3, az3 = world[a]
        bx3, by3, bz3 = world[b]
        # Route long operands around intervening operation levels on their own plane.
        bend = 0
        if operand:
            side = -1 if (ax < bx if typed_wire else relation.endswith("1")) else 1
            if multiplicity[a, b] > 1:
                bend = side * 0.65
            elif by3 - ay3 > 2.1:
                bend = side * 0.95
        mx, my, _ = camera.project(((ax3 + bx3) / 2 + bend, (ay3 + by3) / 2, (az3 + bz3) / 2))
        if typed_wire and multiplicity[a, b] > 1:
            remaining[a, b] -= 1
            offset = (remaining[a, b] - (multiplicity[a, b]-1)/2)*32
            dx, dy = bx - ax, by - ay
            length = max(hypot(dx, dy), 1)
            mx = (ax+bx)/2 - dy/length*offset
            my = (ay+by)/2 + dx/length*offset
            bend = 1
        if call:
            # Two arcs can share the OCR port. Offset their middles in screen space.
            dx, dy = bx - ax, by - ay
            length = max(hypot(dx,dy), 1)
            side = -1 if link.link.input_type == "Fahrenheit" else 1
            mx -= side * dy / length * min(45, length * .23)
            my += side * dx / length * min(45, length * .23)
        start = hypot(mx - ax, my - ay)
        end = hypot(bx - mx, by - my)
        scene_wire = bool(target.record and target.record.scene)
        if start + end <= radii[a] + radii[b] + 3 or min(start, end) < 0.1:
            if not (scene_wire or typed_wire):
                continue
            # Distinct scene operations can nearly coincide in this projection.
            # Bend the arrow around their silhouettes so the connection stays visible.
            mx = (ax + bx)/2 + max(radii[a],radii[b]) + 13
            my = (ay + by)/2 - max(radii[a],radii[b]) - 11
            start,end = hypot(mx-ax,my-ay),hypot(bx-mx,by-my)
            bend = 1
        # Trim at the sphere boundaries so the direction remains visible.
        tx, ty = ax + (mx - ax) * radii[a] / start, ay + (my - ay) * radii[a] / start
        ux, uy = bx - (bx - mx) * (radii[b] + 1) / end, by - (by - my) * (radii[b] + 1) / end
        canvas.create_line(
            tx,
            ty,
            mx,
            my,
            ux,
            uy,
            smooth=bool(bend or call),
            arrow="last",
            arrowshape=(12, 14, 6) if call else (7, 8, 3),
            width=(4 if emphasis else 2.6) if call else 2 if emphasis else 1.5,
            dash=(6, 3) if (call and not carried) or relation == "Groups by domain" or kind == "control" else (),
            fill=mix(SCENE_BG, paint, weight),
            tags=(("spatial-edge", "context-call", "link:"+link.key, "link-used" if carried else "link-registered")
                  if call else ("spatial-edge", "dependency", f"edge:{ordinal}") + (("shared-operand",) if kind == "shared" else ()) +
                  (("scene-wire", "role:"+relation) if scene_wire and graph.nodes[a].kind == target.kind == "Operation" else ())),
        )
        if call and (chosen or carried) and hypot(bx-ax,by-ay)>105:
            vx,vy = ux-tx,uy-ty
            size=max(1,hypot(vx,vy))
            dx,dy=vx/size,vy/size
            cx,cy=(tx+2*mx+ux)/4,(ty+2*my+uy)/4
            tags=("context-call","link:"+link.key,"link-caption")
            # An arrow at the midpoint keeps the direction visible even when the receiving node has a label.
            canvas.create_polygon(cx+6*dx,cy+6*dy,cx-5*dx-4*dy,cy-5*dy+4*dx,
                                  cx-5*dx+4*dy,cy-5*dy-4*dx,fill=paint,outline="",tags=tags)
            title=(transfers[link.key].get("ports",{}).get(b,transfers[link.key]["value"]) if carried
                   else graph.nodes[b].title+" input" if link.policy else link.link.input_type+" input")
            font=(FONT,-13,"bold")
            half=int(canvas.tk.call("font","measure",font,title))/2+7
            if len(points) <= 64:
                # A crossing can pass through another instruction in the
                # projected picture. Keep the carried value off its marker.
                for ox,oy in ((0,0), (0,34), (0,-22), (36,0), (-36,0)):
                    px,py = cx+ox, cy+oy
                    if all(abs(px-x) > half+radii.get(k,6)+3 or
                           abs(py-16-y) > 12+radii.get(k,6)
                           for k,(x,y,_) in points.items() if k not in hidden):
                        cx,cy = px,py
                        break
            canvas.create_rectangle(cx-half,cy-25,cx+half,cy-8,fill=SCENE_BG,
                                    outline=mix(SCENE_BG,paint,.70),tags=tags)
            occupied.add((cx-half-2,cy-27,cx+half+2,cy-6))
            canvas.create_text(cx,cy-16,text=title,fill=paint,font=font,tags=tags)


class _Occupied:
    """Small screen-space bins keep label placement local during orbit."""

    def __init__(self):
        self.bins = defaultdict(list)

    def cells(self, rect):
        x1, y1, x2, y2 = rect
        for x in range(floor(x1 / 72), floor(x2 / 72) + 1):
            for y in range(floor(y1 / 40), floor(y2 / 40) + 1):
                yield x, y

    def add(self, rect):
        for cell in self.cells(rect):
            self.bins[cell].append(rect)

    def free(self, rect):
        x1, y1, x2, y2 = rect
        return all(
            x2 < a or c < x1 or y2 < b or d < y1
            for cell in self.cells(rect)
            for a, b, c, d in self.bins.get(cell, ())
        )


def _label_rect(x, y, radius, w, h, occupied, width, height, primary):
    offsets = [
        (radius + 5, -h / 2),
        (-radius - 5 - w, -h / 2),
        (-w / 2, -radius - 4 - h),
        (-w / 2, radius + 4),
        (radius + 4, -radius - 2 - h),
        (-radius - 4 - w, radius + 2),
    ]
    offsets.extend(
        (
            (-radius - 4 - w, -radius - 2 - h),
            (radius + 4, radius + 2),
            (-3 * w / 4, -radius - 6 - h),
            (-w / 4, radius + 6),
        )
    )
    if primary:
        offsets.extend(((radius + 10, -h - 18), (-radius - 10 - w, h + 10), (radius + 10, h + 12)))
    for dx, dy in offsets:
        x1, y1 = x + dx, y + dy
        rect = (x1, y1, x1 + w, y1 + h)
        if (
            x1 >= 3
            and y1 >= 3
            and rect[2] <= width - 3
            and rect[3] <= height - 3
            and occupied.free(rect)
        ):
            occupied.add(rect)
            return rect
    return None


def _context_caption(x, y, w, h, occupied, width, height):
    """Keep names near their group, visible and clear of already placed labels."""
    if not (-w <= x <= width and -h <= y <= height) or width < w+6 or height < h+6:
        return None
    x = min(max(3, x), width-w-3)
    y = min(max(3, y), height-h-3)
    candidates = ((dx*25, dy*22) for dx in range(-4, 5) for dy in range(-4, 5))
    for dx, dy in sorted(candidates, key=lambda offset: hypot(*offset)):
        px, py = x+dx, y+dy
        box = (px-2, py-2, px+w+2, py+h+2)
        if 0 <= box[0] and box[2] < width and 0 <= box[1] and box[3] < height and occupied.free(box):
            occupied.add(box)
            return px, py
    return None


def context_frames(canvas, groups, points, occupied, selected, hidden):
    """Reserve a header and concept labels for each context in the overview."""
    labels = set()
    caption_rows = []
    width, height = canvas.winfo_width(), canvas.winfo_height()
    for name, records in groups.items():
        roots = {"domain:"+r.contract["domain"] for r in records}
        keys = set(roots)
        for record in records:
            keys.add(record.key)
            keys.update(f"{record.key}/{i}" for i in range(record.step_count))
        roots.difference_update(hidden)
        if not roots:
            continue
        xs, ys, _ = zip(*(points[k] for k in keys if k in points and k not in hidden))
        color = COLORS.get(name, CONCEPT)
        font = (FONT,-13,"bold")
        title_w = int(canvas.tk.call("font","measure",font,name)) + 14
        root_font = (FONT,-11 if width < 640 else -12,"bold")
        names = {k:k[7:].replace("_"," ").capitalize() for k in roots}
        sizes = {k:int(canvas.tk.call("font","measure",root_font,text)) + 10 for k,text in names.items()}
        root_y = min(points[k][1] for k in roots) - 21
        root_left = -float("inf")
        cards = []
        for k in sorted(roots,key=lambda k:(points[k][0],k)):
            label_w = sizes[k]
            x = max(root_left, points[k][0]-label_w/2)
            cards.append((k,x,label_w))
            root_left = x + label_w + 3
        # Spread the captions around the actual root centers. Anchoring the first
        # long caption alone would push the last one into the neighboring layer.
        center_shift = sum(points[k][0]-(x+w/2) for k,x,w in cards)/len(cards)
        cards = [(k,x+center_shift,w) for k,x,w in cards]
        # At the minimum window size adjacent layers may have longer captions
        # than their world-space gap. Move only the captions, retaining leaders.
        start, end = cards[0][1], cards[-1][1]+cards[-1][2]
        for row_y, row_end in caption_rows:
            if abs(row_y-root_y) < 19 and start <= row_end < end:
                offset = row_end + 5 - start
                if end+offset < width:
                    cards = [(k,x+offset,w) for k,x,w in cards]
                    start, end = start+offset, end+offset
        caption_rows.append((root_y,end))
        left = min(min(xs)-12,cards[0][1]-3)
        top = min(min(ys)-13,root_y-10)-23
        right = max(max(xs)+12,left+title_w,cards[-1][1]+cards[-1][2]+3)
        bottom = max(ys)+12
        canvas.create_rectangle(left,top,right,bottom,outline=mix(SCENE_BG,color,.34),
                                dash=(4,4),tags=("context-frame",))
        tags = ("context-title","context:"+name)
        header = _context_caption(left, top, title_w, 20, occupied, width, height)
        if header:
            hx, hy = header
            if hypot(hx-left, hy-top) > 8:
                canvas.create_line(left, top, hx+3, hy+12, fill=mix(SCENE_BG,color,.45))
            canvas.create_rectangle(hx,hy,hx+title_w,hy+20,fill=mix(SCENE_BG,color,.13),
                                    outline=mix(SCENE_BG,color,.45),tags=tags)
            canvas.create_text(hx+7,hy+10,text=name,anchor="w",font=font,fill=color,tags=tags)
        for k,x,label_w in cards:
            if x+label_w < 0 or x > width or root_y < 0 or root_y > height:
                continue
            box = _context_caption(x, root_y-8, label_w, 17, occupied, width, height)
            if box is None:
                continue
            x, y = box
            px,py,_ = points[k]
            tags = ("spatial-node", "node:"+k, "context-root-label")
            canvas.create_line(px,py,min(max(px,x+2),x+label_w-2),y+8,fill=mix(SCENE_BG,color,.55))
            canvas.create_rectangle(x,y,x+label_w,y+17,fill="#203a30",
                                    outline=color if k==selected else "#456454",tags=tags)
            canvas.create_text(x+5,y+8,text=names[k],anchor="w",fill="#f0f6ef",font=root_font,tags=tags)
            labels.add(k)
    return labels


def draw_spatial(canvas, projection, world, camera, selected, *, lanes=None, hidden=(), lit=(), active_key=None, context=None, selected_link=None, selected_edge=None, transfers=()):
    """Draw real projection edges; all pickable primitives carry the original node key."""
    if not world:
        return {}
    width, height = canvas.winfo_width(), canvas.winfo_height()
    points = {key: camera.project(xyz) for key, xyz in world.items()}
    if lanes is None:
        lanes = {record.key: i for i, record in enumerate(projection.records)}
    colors = {r.key: PATH_COLORS[lanes[r.key] % len(PATH_COLORS)] for r in projection.records}
    styles = {}
    for key, node in projection.nodes.items():
        if node.kind in ("Planner", "Policy"):
            styles[key] = ("#edb9ff", 13, 1)
        elif node.kind == "Concept":
            styles[key] = (CONCEPT, 13, 1)
        elif node.kind == "Procedure":
            styles[key] = (colors[node.record.key], 10, 2)
        elif node.record.scene and node.index is not None:
            from moc_scene_memory_view import COLORS as scene_colors
            typ = node.record.scene["nodes"][node.index]["kind"]
            styles[key] = (scene_colors.get(typ, AMBER), 8 if typ in ("mesh","output") else 6, 3 if typ=="output" else 4)
        elif node.record.decoded:
            kind = node.record.decoded["nodes"][node.index]["kind"]
            color = {"input": "#86cbed", "constant": "#b5a5dd", "output": "#88deb6",
                     "result": "#88deb6"}.get(kind, AMBER)
            styles[key] = (color, 8 if kind in ("output", "result") else 6, 3 if kind in ("output", "result") else 4)
        elif node.record.graph and node.index == node.record.graph["output"]:
            styles[key] = (colors[node.record.key], 8, 3)
        else:
            styles[key] = (AMBER, 6, 4)
    factor = min(1.22, max(0.71, (camera.scale / 42) ** 0.25))
    radii = {k: radius * factor for k, (_, radius, _) in styles.items()}
    groups = projection.contexts.primary_groups(context)
    grouped = len(groups) > 1
    occupied = _Occupied()
    root_labels = set()
    if grouped:
        if camera.scale < 21:
            radii = {key: value*.70 for key,value in radii.items()}
        for key, (x, y, _) in points.items():
            if key not in hidden:
                r = radii[key] + 3
                occupied.add((x-r, y-r, x+r, y+r))
        root_labels = context_frames(canvas, groups, points, occupied, selected, hidden)
    else:
        footprint_grid(canvas, world, camera)
    pathway_planes(canvas, projection, world, camera, colors)
    _draw_edges(canvas, projection, points, world, camera, radii, colors, selected, hidden, lit, active_key, selected_link, selected_edge, transfers, occupied)
    visible = [
        k for k, (x, y, _) in points.items() if k not in hidden and -15 <= x <= width + 15 and -15 <= y <= height + 15
    ]
    ordered = sorted(visible, key=lambda k: points[k][2])
    active = projection.nodes.get(selected)
    peers = ()
    if active and active.kind == "Operation":
        signature = definition(active.record, active.index)
        peers = (projection.contexts.occurrences[signature] if signature else projection.by_op[
            (active.domain, active.record.contract.get("bank"), active.record.step_name(active.index))])
    for key in ordered:
        x, y, _ = points[key]
        r = radii[key]
        color, _, rank = styles[key]
        tags = ("spatial-node", "node:" + key)
        if projection.nodes[key].kind in ("Planner", "Policy"):
            policy_link = next(d for d in projection.dendrites.values() if d.sender==key)
            color="#95edbc" if policy_link.key in transfers else color
            canvas.create_polygon(x,y-r,x+r,y,x,y+r,x-r,y,fill=mix(SCENE_BG,color,.34),
                                  outline=color,width=3 if policy_link.key==selected_link else 2,
                                  tags=(*tags,"planner-endpoint" if policy_link.planner else "policy-endpoint","link:"+policy_link.key))
            occupied.add((x-r-3,y-r-3,x+r+3,y+r+3))
            continue
        if key in lit:
            color = "#91efbc"
        if key == active_key:
            canvas.create_oval(x-r-7, y-r-7, x+r+7, y+r+7, outline="#d4ff75", width=3,
                               tags=(*tags, "trace-active"))
        selected_node = key == selected
        if selected_node or key in peers or rank == 3:
            halo = r + (5 if selected_node else 3)
            canvas.create_oval(
                x - halo,
                y - halo,
                x + halo,
                y + halo,
                fill="",
                outline=mix(SCENE_BG, color, 0.98 if selected_node else 0.6),
                width=2 if selected_node else 1,
                dash=(3, 3) if key in peers and not selected_node else (),
                tags=tags,
            )
        canvas.create_oval(
            x - r, y - r, x + r, y + r, fill=mix(SCENE_BG, color, 0.53), outline=color, tags=tags
        )
        canvas.create_oval(
            x - 0.85 * r,
            y - 0.85 * r,
            x + 0.69 * r,
            y + 0.69 * r,
            fill=mix(SCENE_BG, color, 0.88),
            outline="",
            tags=tags,
        )
        canvas.create_oval(
            x - 0.59 * r,
            y - 0.63 * r,
            x - 0.08 * r,
            y - 0.13 * r,
            fill=mix(color, "#ffffff", 0.52),
            outline="",
            tags=tags,
        )
        occupied.add((x - r - 3, y - r - 3, x + r + 3, y + r + 3))
    # Give concept and pathway names first choice of label space, then result and operand names.
    for key in sorted(visible, key=lambda k: (k != selected, styles[k][2], -points[k][2])):
        if key in root_labels:
            continue
        node = projection.nodes[key]
        x, y, _ = points[key]
        color, _, rank = styles[key]
        if grouped and camera.scale < 21 and rank > 1 and key not in (selected,active_key):
            continue
        featured = rank < 3 or key == selected or key == active_key
        font = (FONT, -14, "bold") if featured else (FONT, -12)
        text = node.title
        if node.kind == "Operation":
            if len(projection.records) > 1 and text.startswith("Constant "):
                text = "Const " + text.removeprefix("Constant ")
            text = f"{node.index}  {text}" if node.record.graph else text
        w = int(canvas.tk.call("font", "measure", font, text)) + 12
        h = 23 if featured else 18
        rect = _label_rect(x, y, radii[key], w, h, occupied, width, height, featured)
        if rect is None and ((grouped and node.kind == "Concept") or
                             (len(projection.records) == 1 and node.record and node.record.decoded)):
            # Dense overview roots need labels too. Use a short leader when the
            # adjacent spots are already occupied by other labels or node dots.
            for distance in (24, 41, 60, 80):
                rect = _label_rect(x,y,distance,w,h,occupied,width,height,True)
                if rect is not None:
                    lx = min(max(x,rect[0]),rect[2])
                    ly = min(max(y,rect[1]),rect[3])
                    canvas.create_line(x,y,lx,ly,fill=mix(SCENE_BG,color,.62))
                    break
        if rect is None:
            continue
        x1, y1, x2, y2 = rect
        tags = ("spatial-node", "node:" + key)
        if featured:
            canvas.create_rectangle(
                x1,
                y1,
                x2,
                y2,
                fill=mix(SCENE_BG, color, 0.10),
                outline=mix(SCENE_BG, color, 0.47),
                tags=tags,
            )
        else:
            canvas.create_rectangle(x1, y1, x2, y2, fill=SCENE_BG, outline="", tags=tags)
        canvas.create_text(
            x1 + 6,
            (y1 + y2) / 2,
            text=text,
            font=font,
            anchor="w",
            fill="#f0f6ef" if featured else "#dae5dc",
            tags=tags,
        )
    if grouped:
        canvas.tag_raise("context-title")
        canvas.tag_raise("context-root-label")
    return {key: (x, y) for key, (x, y, _) in points.items()}
