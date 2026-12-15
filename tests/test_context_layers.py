import os
from pathlib import Path
import sys
import tempfile
import tkinter as tk
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_context_layers import IMAGES, PRICES, UNITS, definition
from moc_memory import Projection, Record, export_records
from moc_memory_desktop import GROUNDED, MemoryView
from moc_spatial_layout import layout


class ContextIndexTests(unittest.TestCase):
    def test_cross_domain_opcode_identity_includes_literal_and_schema(self):
        records = export_records(ROOT/"docs/experiments/2026-12-07-ram-pathways/learned-graph.json")
        rec = records[0]
        other = Record({**rec.contract, "domain":"purchase_adjustment"},rec.program,{},graph=rec.graph)
        legacy = Record({"domain":"lab"},["read_ocr","multiply"],{})
        g = Projection([*records, other, legacy])
        self.assertEqual({r.key for r in g.contexts.layers[PRICES]}, {r.key for r in [*records,other]})
        self.assertNotIn(IMAGES,g.contexts.tags[legacy.key])
        self.assertEqual(set(layout(g)),set(g.nodes))
        self.assertTrue(any(s.startswith("Purchase adjustment") for s in g.contexts.overlaps("percentage_change")))
        self.assertFalse(list(g.contexts.overlaps("lab")))
        for i, item in enumerate(other.graph["nodes"]):
            if item["op"]=="constant":
                peers=g.contexts.occurrences[definition(other,i)]
                self.assertTrue(all(g.nodes[k].record.graph["nodes"][g.nodes[k].index]["value"] == item["value"]
                                    for k in peers))

    def test_secondary_memberships_keep_one_original_node_and_operand_edges(self):
        records=export_records(ROOT/"docs/experiments/2026-12-07-grounded-pairs/learned-graph.json")
        g=Projection(records)
        self.assertEqual({r.contract["domain"] for r in g.contexts.members[UNITS]}, {"oven","radio","temperature"})
        self.assertEqual({r.contract["domain"] for r in g.contexts.layers[IMAGES]}, {"museum","oven","radio"})
        self.assertEqual(len(layout(g)),len(g.nodes))
        oven=next(r for r in records if r.contract["domain"]=="oven")
        keys=set(layout(Projection([oven]),UNITS))
        self.assertTrue(keys<=set(g.nodes))
        self.assertCountEqual([e for e in g.edges if e[0] in keys and e[1] in keys],Projection([oven]).edges)


@unittest.skipUnless(os.environ.get("DISPLAY"), "WSLg display required")
class ContextLayerNavigationTests(unittest.TestCase):
    def setUp(self):
        root=tk.Tk()
        self.addCleanup(root.destroy)
        self.root=root
        root.geometry("1180x780")
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.view=MemoryView(root,ROOT/"docs/experiments",database=Path(self.tmp.name)/"unused.db")
        self.view.open_published(GROUNDED)
        root.update()

    def test_visible_root_labels_click_layer_and_inspect_both_memberships(self):
        view=self.view
        c=view.canvas
        texts=[i for i in c.find_withtag("context-title") if c.type(i)=="text"]
        self.assertEqual(len(texts),4)
        root_labels=[i for i in c.find_withtag("spatial-node") if c.type(i)=="text"
                     and any(t.startswith("node:domain:") for t in c.gettags(i))]
        self.assertEqual(len(root_labels),len(view.projection.groups))
        boxes=[c.bbox(i) for i in texts+root_labels]
        for index,(a,b,d,e) in enumerate(boxes):
            self.assertTrue(0<=a<d<=c.winfo_width() and 0<=b<e<=c.winfo_height())
            for f,g,h,j in boxes[:index]:
                self.assertFalse(a<h and d>f and b<j and e>g)
        label=next(i for i in texts if c.itemcget(i,"text")==IMAGES)
        x1,y1,x2,y2=c.bbox(label)
        x,y=(x1+x2)//2,(y1+y2)//2
        for ev in ("<Motion>","<ButtonPress-1>","<ButtonRelease-1>"):
            c.event_generate(ev,x=x,y=y)
        self.root.update()
        self.assertEqual(view.layer_picker.get(),IMAGES)
        self.assertEqual(len(view.projection.groups),3)
        view.select("domain:oven")
        self.assertIn("read_ocr",view.details.get("1.0","end"))
        self.assertIn("equivalent_scales",view.details.get("1.0","end"))
        view.set_mode("2D")
        view.pick_layer(UNITS)
        self.assertIn("domain:oven",view.projection.groups)
        self.assertIn("domain:temperature",view.projection.groups)
        self.assertEqual(set(view.coords),set(view.projection.nodes))
        view.pick_layer("All contexts")
        self.assertEqual(len([i for i in c.find_withtag("context-title") if c.type(i)=="text"]),4)
