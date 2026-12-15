"""Use the real WSLg Tk controls to find personal scene records; capture only this window."""
from ctypes import CDLL, POINTER, Structure, c_int, c_uint, c_ulong, c_void_p, c_char_p, string_at
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys
import tkinter as tk
import zlib
import numpy as np

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(ROOT/"scripts"))
from path_desktop import Desktop
from path_native_client import STATE

STUDIO="9dea2203564c6fc069db0c748ad3af9103c2ebaecf4e54087014c0a062cd97e9"


def packed():
    p=STATE/"pathways"
    return {f.name:sha256(f.read_bytes()).hexdigest() for glob in ("*.apm","scene-pathways-v1/*.bin") for f in p.glob(glob)}


def capture(root,path, *, min_colors=25):
    """Read the Tk X drawable, ignoring other windows and recording actual widget pixels."""
    class XImage(Structure):
        _fields_=[("width",c_int),("height",c_int),("offset",c_int),("format",c_int),("data",c_void_p),
                  ("byte_order",c_int),("bitmap_unit",c_int),("bitmap_bit_order",c_int),("bitmap_pad",c_int),
                  ("depth",c_int),("stride",c_int),("bpp",c_int),("red",c_ulong),("green",c_ulong),("blue",c_ulong)]
    x=CDLL("libX11.so.6")
    x.XOpenDisplay.argtypes=[c_char_p];x.XOpenDisplay.restype=c_void_p
    x.XGetImage.argtypes=[c_void_p,c_ulong,c_int,c_int,c_uint,c_uint,c_ulong,c_int];x.XGetImage.restype=POINTER(XImage)
    x.XDestroyImage.argtypes=[POINTER(XImage)];x.XCloseDisplay.argtypes=[c_void_p]
    display=x.XOpenDisplay(None)
    assert display
    w,h=root.winfo_width(),root.winfo_height()
    pointer=x.XGetImage(display,root.winfo_id(),0,0,w,h,c_ulong(-1).value,2)
    try:
        native=pointer.contents
        assert native.bpp==32 and native.byte_order==0
        raw=string_at(native.data,native.stride*h)
        rgba=np.frombuffer(raw,dtype="<u4").reshape(h,native.stride//4)[:,:w]
        rgb=np.dstack([(rgba & mask)//(mask & -mask) for mask in (native.red,native.green,native.blue)]).astype(np.uint8)
    finally:
        x.XDestroyImage(pointer);x.XCloseDisplay(display)
    def chunk(name,b):
        return struct.pack(">I",len(b))+name+b+struct.pack(">I",zlib.crc32(name+b)&0xffffffff)
    buffer=b"".join(b"\x00"+row.tobytes() for row in rgb)
    assert np.unique(rgb.reshape(-1,3)[::8],axis=0).shape[0]>=min_colors
    path.write_bytes(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",w,h,8,2,0,0,0))+
                     chunk(b"IDAT",zlib.compress(buffer))+chunk(b"IEND",b""))
    return [w,h]


def main():
    before=packed(); root=tk.Tk(); app=Desktop(root,history=lambda:[])
    root.geometry("1280x825+12+12")
    errors=[]
    root.report_callback_exception=lambda t,v,tb:errors.append(str(v))
    out={}
    def settle():
        ready=tk.BooleanVar(root);root.after(55,ready.set,True);root.wait_variable(ready);root.update_idletasks()
    def pick(box,text):
        box.set(text);box.event_generate("<<ComboboxSelected>>");settle()
    try:
        app.open_page("Memory");settle();v=app.memory
        initial=[r for r in v.full_projection.records if r.scene]
        out["personal_graphs"]=[{"graph_id":r.scene["id"],"title":r.title,"nodes":len(r.scene["nodes"]),"edges":len(r.scene["edges"])} for r in initial]
        assert len(initial)>=2 and all(f"{r.key}/0" not in v.projection.nodes for r in initial)
        v.scene_shortcut.invoke();settle()
        assert v.layer_picker.get()=="Image generation"
        studio=next(r for r in initial if r.scene["id"]==STUDIO)
        pick(v.focus_path,studio.title)
        full_edges=len(v.canvas.find_withtag("spatial-edge"))
        assert len(v.projection.nodes)==len(studio.scene["nodes"])+2 and full_edges==len(studio.scene["edges"])+2, (len(v.projection.nodes), full_edges, v.empty, v.focus_path.get(), errors)
        nav=v.scene_controls
        pick(nav.family,"Meshes")
        target=next(k for k in nav.ids if "ring" in k.lower())
        pick(nav.picker,target)
        node=v.projection.nodes[v.selected]
        assert node.index==next(p["mesh_id"] for p in studio.scene["ports"] if p["object"]=="ring")
        out.update(selected_graph=STUDIO,selected_node=node.index,canvas_scene_nodes=len(v.projection.nodes)-2,
                   canvas_scene_edges=full_edges-2,inspector=v.details.get("1.0","end-1c"), scene_choices=list(v.focus_path["values"]))
        assert "material" in out["inspector"].lower() and "geometry" in out["inspector"].lower()
        a=next(k for k in nav.targets if k.endswith("  material"))
        pick(nav.links,a)
        mat=v.projection.nodes[v.selected];assert mat.index==next(p["material_id"] for p in studio.scene["ports"] if p["object"]=="ring")
        out["material_node"]=mat.index
        assert "#ff8a2a" in v.details.get("1.0","end-1c") and "Opcode" in v.fields.get("1.0","end-1c")
        pick(nav.family,"Meshes");pick(nav.picker,target)
        nav.adjacent.invoke();settle()
        neighbors=nav.visible(v.projection); assert len(neighbors)>3 and len(v.canvas.find_withtag("spatial-edge"))<full_edges
        # Exercise real 3D canvas hit testing. A selected node must be clickable away from any menu.
        x,y=map(round,v.coords[v.selected])
        v.canvas.event_generate("<ButtonPress-1>",x=x,y=y);v.canvas.event_generate("<ButtonRelease-1>",x=x,y=y);settle()
        assert v.projection.nodes[v.selected].index==node.index
        out["neighborhood_nodes"]=len(neighbors);out["neighborhood_edges"]=len(v.canvas.find_withtag("spatial-edge"))
        out["window_size"]=capture(root,HERE/"memory-scene.png")
        v.set_mode("2D");settle()
        v.reset_camera();settle()
        assert v.selected==node.key and v.canvas.find_withtag("flat-key:"+node.key)
        x,y=v.coords[mat.key]
        x=round(x-v.canvas.canvasx(0));y=round(y-v.canvas.canvasy(0))
        for ev in ("<Motion>","<ButtonPress-1>","<ButtonRelease-1>"):v.canvas.event_generate(ev,x=x,y=y)
        settle()
        assert v.selected==mat.key
        out["clicked_2d_material"]=mat.index
        nav.adjacent.invoke();settle()
        assert len(v.canvas.find_withtag("flat-node"))==len(v.projection.nodes)*3
        other=next(r for r in initial if r.scene["id"]!=STUDIO)
        assert v.open_scene_graph(other.scene["id"])
        assert v.projection.records[0].scene["id"]==other.scene["id"] and "Scene graph ID" in v.fields.get("1.0","end-1c")
        assert v.open_scene_graph(STUDIO);assert not v.open_scene_graph("0"*64)
        assert not errors,errors
    finally:
        app.close()
    out["persistent_files_unchanged"]=before==packed();assert out["persistent_files_unchanged"]
    (HERE/"native-memory-scene.json").write_text(json.dumps(out,indent=2,ensure_ascii=False)+"\n")
    print("Graphs",len(initial),"selected",node.index,"material",mat.index,"2D and 3D verified")

if __name__=="__main__":
    main()
