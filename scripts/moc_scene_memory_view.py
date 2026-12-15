"""Navigation and inspector for an admitted, decoded Three.js construction graph."""
import json
import tkinter as tk
from tkinter import ttk

from desktop_sizes import format_size
from desktop_style import FONT, MUTED, PANEL, label

COLORS = {"geometry":"#9bb9fb", "material":"#e6a7e7", "mesh":"#78dcb3",
          "camera":"#aacbee", "light":"#eac982", "output":"#ffd77e", "mutation":"#83b9af"}
KINDS = {"geometry":"Geometry", "material":"Materials", "mesh":"Meshes", "light":"Lights",
         "camera":"Camera", "mutation":"Property changes", "output":"Output"}


def named(scene, idx):
    return f"#{idx}  {scene['nodes'][idx]['title']}"


def pretty_input(value):
    if isinstance(value,dict) and set(value)=={"ref"}:
        return f"node #{value['ref']}"
    return json.dumps(value,ensure_ascii=False,separators=(", ",": "))


class SceneNavigation:
    def __init__(self, host, parent):
        self.host = host
        self.bar = tk.Frame(parent,bg=PANEL)
        self.bar.grid(row=3,column=0,columnspan=3,sticky="ew",pady=(6,0))
        self.bar.columnconfigure(2, weight=1)
        label(self.bar,"Nodes",bg=PANEL,color=MUTED,size=10).grid(row=0,column=0,sticky="w",padx=(0,6))
        self.family = ttk.Combobox(self.bar,state="readonly",width=14,font=(FONT,10))
        self.family.grid(row=0,column=1,sticky="w",padx=(0,6))
        self.family.bind("<<ComboboxSelected>>",self.filter)
        self.picker = ttk.Combobox(self.bar,state="readonly",width=24,font=(FONT,10))
        self.picker.grid(row=0,column=2,sticky="ew",padx=(0,6))
        self.picker.bind("<<ComboboxSelected>>",self.choose)
        self.near = tk.BooleanVar(self.bar,value=False)
        self.adjacent = ttk.Checkbutton(self.bar,text="Neighbors only",variable=self.near,command=self.change_scope)
        self.adjacent.grid(row=0,column=3,sticky="e")
        label(self.bar,"Follow edge",bg=PANEL,color=MUTED,size=10).grid(row=1,column=0,columnspan=2,sticky="w",pady=(5,0))
        self.links = ttk.Combobox(self.bar,state="readonly",font=(FONT,10))
        self.links.grid(row=1,column=2,columnspan=2,sticky="ew",pady=(5,0))
        self.links.bind("<<ComboboxSelected>>",self.follow)
        self.bar.grid_remove()
        self.record = None
        self.ids, self.targets = {}, {}

    def sync(self,record,index):
        old = self.record
        self.record = record
        if record is None:
            self.near.set(False)
            self.bar.grid_remove()
            return
        scene = record.scene
        self.bar.grid()
        if old is None or old.key != record.key:
            self.near.set(False)
            groups = sorted({KINDS.get(n["kind"],"Scene setup") for n in scene["nodes"]})
            self.family.configure(values=["All types",*groups])
            self.family.set("All types")
        self.ids = {named(scene,n["id"]):n["id"] for n in scene["nodes"] if self.family.get()=="All types" or
                    self.family.get()==KINDS.get(n["kind"],"Scene setup")}
        self.picker.configure(values=list(self.ids))
        self.picker.set(named(scene,index) if index is not None and named(scene,index) in self.ids else "Choose a node")
        self.targets = {}
        self.adjacent.configure(state="normal" if index is not None else "disabled")
        if index is None:
            self.near.set(False)
        for edge in scene["edges"] if index is not None else ():
            a,b,role=edge["from"],edge["to"],edge["role"].replace("_"," ")
            if index in (a,b):
                target = b if index==a else a
                text = f"{'To' if index==a else 'From'} {named(scene,target)}  ·  {role}"
                self.targets[text]=target
        self.links.configure(values=list(self.targets),state="readonly" if self.targets else "disabled")
        self.links.set("Choose a connection" if self.targets else "Select a node to inspect connections")

    def filter(self,_event=None):
        n = self.host.projection.nodes.get(self.host.selected)
        self.sync(self.record,n.index if n else None)

    def choose(self,_event=None):
        i=self.ids.get(self.picker.get())
        if i is not None:
            self.host.select(f"{self.record.key}/{i}",reveal=True)

    def follow(self,_event=None):
        i=self.targets.get(self.links.get())
        if i is not None:
            self.family.set("All types")
            self.host.select(f"{self.record.key}/{i}",reveal=True)

    def change_scope(self):
        self.host.reset_camera(redraw=False)
        self.host.draw()
        if self.host.mode.get()=="2D":
            self.host.reset_camera()

    def visible(self,projection):
        r=self.record
        active=projection.nodes.get(self.host.selected)
        if not r or not self.near.get() or not active or active.index is None:
            return None
        i=active.index
        return {f"{r.key}/{v}" for edge in r.scene["edges"] if i in (edge["from"],edge["to"]) for v in (edge["from"],edge["to"])} | {active.key}


def inspect_scene(host,node):
    record=node.record
    scene=record.scene
    if scene.get("error"):
        host.write(host.details,[("Scene checkpoint unavailable",scene["error"])])
        host.write(host.fields,[("Scene graph ID",scene.get("id") or "Unavailable")])
        return
    i=node.index
    stored=[("Scene graph ID",scene["id"]),("Admission contract ID",record.key),
            ("Encoding",f"{scene['format']} · Graph {format_size(scene['bytes'], exact=True)} · Packed {format_size(scene['packed_bytes'], exact=True)}")]
    if i is None:
        fields=[("Learned scene",scene["title"]),("Construction graph",f"{len(scene['nodes'])} nodes · {len(scene['edges'])} typed connections"),
                ("Program output",named(scene,scene["output"])),("Camera",named(scene,scene["camera_id"])),
                ("Mesh materials","\n".join(f"{p['object']} · {p['geometry']} · #{p['color']:06x}" for p in scene["ports"] if isinstance(p.get("color"),int)))]
        if scene.get("fixed_composition"):
            fields.insert(1, ("Binding", "Original prompt and canvas size · stored scene parameters"))
    else:
        item=scene["nodes"][i]
        fields=[("Scene instruction",f"#{i}  {item['title']}"),("Instruction type",item["kind"].capitalize()+" · "+item["family"]),
                ("Three.js operation",item["primitive"])]
        ports=[p for p in scene["ports"] if i in (p["material_id"],p["mesh_id"])]
        for port in ports:
            fields.append(("Mesh binding",f"{port['object']} · {port['geometry']} · {named(scene,port['material_id'])}"))
            if isinstance(port.get("color"),int):
                fields.append(("Stored material color",f"#{port['color']:06x}"))
        if item["inputs"]:
            fields.append(("Stored arguments","\n".join(f"{pos}.  {pretty_input(v)}" for pos,v in enumerate(item["inputs"],1))))
        for endpoint,title,other in (("to","Inputs to this node","from"),("from","Consumers of this node","to")):
            edges=[f"{e['role'].replace('_',' ')}   {named(scene,e[other])}" for e in scene["edges"] if e[endpoint]==i]
            if edges:
                fields.append((title,"\n".join(edges)))
        stored[:0]=[("Instruction in packed program",f"Node #{i} · {item['primitive']}"),
                    ("Record offset and size",f"Byte {item['packed_offset']} · {format_size(item['encoded_bytes'], exact=True)}"),
                    ("Opcode",f"0x{item['opcode']:02x}"),("Encoded record",item["hex"])]
    host.write(host.details,fields)
    host.write(host.fields,stored)
