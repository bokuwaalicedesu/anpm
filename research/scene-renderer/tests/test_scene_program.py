"""Static teacher compilation, dataflow, editable slots and renderer fidelity."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
from scene_program import (compile_scene, emit_scene, inspect_scene, material_meshes,
                           UnsupportedScene)

SOURCE = BASE.parents[1] / "docs/experiments/2026-12-12-scene-rendering"
STUDIO = SOURCE / "studio-anpm-enabled"
LIGHTHOUSE = SOURCE / "island-1728-anpm-enabled"
MESHES = """
const shared = new THREE.MeshStandardMaterial({color:0xff1234});
const geom = new THREE.BoxGeometry();
const a = new THREE.Mesh(geom,shared);
const b = new THREE.Mesh(geom,shared);
const hidden = new THREE.Mesh(geom,new THREE.MeshBasicMaterial());
scene.add(a,b);
a.position.set(2,3,4);
"""


def module(body):
    return ("export function createScene(THREE) { const scene = new THREE.Scene();"
            "const camera = new THREE.PerspectiveCamera(42,1,0.1,100);" + body +
            "return {scene,camera}; }")


class SceneProgramTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.studio = compile_scene((STUDIO / "scene.mjs").read_text())
        cls.lighthouse = compile_scene((LIGHTHOUSE / "scene.mjs").read_text())

    def test_real_teacher_sources_and_deterministic_recovery(self):
        for directory, packed, objects in [(STUDIO, self.studio, 3), (LIGHTHOUSE, self.lighthouse, 13)]:
            with self.subTest(directory=directory.name):
                source = (directory / "scene.mjs").read_text()
                self.assertEqual(compile_scene(source), packed)
                self.assertLess(len(packed), len(source.encode()))
                self.assertNotIn(b"new THREE.", packed)
                graph = inspect_scene(packed)
                self.assertEqual(len(graph["ports"]), objects)
                self.assertTrue(all(e["from"] < e["to"] for e in graph["edges"]))
                self.assertEqual(graph["nodes"][-1]["primitive"], "output")
                self.assertEqual(emit_scene(packed), emit_scene(bytes(bytearray(packed))))

    def test_constant_loop_unrolling_preserves_roles_and_variable_values(self):
        segments = [p for p in material_meshes(self.lighthouse) if p["object"] == "seg"]
        self.assertEqual(len(segments), 6)
        self.assertEqual(len({p["material_id"] for p in segments}), 6)
        self.assertEqual([p["color"] for p in segments], [0xe8e0d0,0xb23a2e] * 3)
        graph = inspect_scene(self.lighthouse)
        geo_ids = [e["from"] for s in segments for e in graph["edges"]
                   if e["to"] == s["mesh_id"] and e["role"]=="geometry"]
        self.assertEqual([graph["nodes"][i]["inputs"][0] for i in geo_ids],
                         [1.05 - i*0.06 for i in range(6)])

    def test_teacher_local_helpers_and_constant_branches_compile_into_existing_nodes(self):
        helpers = """
        const grey = new THREE.MeshStandardMaterial({color: 0x777777});
        const leaf = new THREE.MeshStandardMaterial({color: 0x148822});
        function makePart(i) {
          return new THREE.Mesh(new THREE.ConeGeometry(1, 2, 6), i % 2 ? leaf : grey);
        }
        function cluster(offset, size) {
          for (let i = 0; i < 2; i++) {
            const part = makePart(i);
            part.position.set(i + offset, 1, 0);
            part.scale.setScalar(size);
            scene.add(part);
          }
        }
        cluster(1, 0.9);
        cluster(3, 1.2);
        """
        graph = compile_scene(module(helpers))
        self.assertEqual([m["color"] for m in material_meshes(graph)],
                         [0x777777, 0x148822, 0x777777, 0x148822])
        self.assertNotIn(b"cluster(", graph)
        nodes = inspect_scene(graph)["nodes"]
        scales = [n["inputs"][1:] for n in nodes if n["primitive"] == "scale.set"]
        self.assertEqual(scales, [[0.9]*3, [0.9]*3, [1.2]*3, [1.2]*3])
        body = emit_scene(graph)
        self.assertNotIn("function cluster", body)
        self.assertEqual(len(material_meshes(compile_scene(body))), 4)
        for bad in ("function recur(){recur();} recur();", "function g(){Math.random();} g();",
                    "function g(x){} g();", "function g(){return globalThis.x;} const w=g();"):
            with self.subTest(bad=bad), self.assertRaises(UnsupportedScene):
                compile_scene(module(bad))

    def test_bounded_for_of_records_scope_and_field_guards(self):
        source = module("""
          const shade = new THREE.MeshStandardMaterial();
          const rock = new THREE.Mesh(new THREE.BoxGeometry(), shade);
          for (const layer of [{h: 2, y: 1}, {h: 3, y: 2}]) {
            const rock = new THREE.Mesh(new THREE.ConeGeometry(1, layer.h, 6), shade);
            rock.position.y = layer.y;
            scene.add(rock);
          }
          scene.add(rock);
        """)
        graph = inspect_scene(compile_scene(source))
        self.assertEqual([n["inputs"][1] for n in graph["nodes"] if n["primitive"] == "ConeGeometry"], [2, 3])
        self.assertEqual([n["inputs"][1] for n in graph["nodes"] if n["primitive"] == "position.y"], [1, 2])
        self.assertEqual(len(graph["ports"]), 3)
        for incorrect in (source.replace("layer.h", "layer.z"),
                          source.replace("for (const layer of [{h: 2, y: 1}, {h: 3, y: 2}])", "for (const layer of shade)"),
                          source.replace("const rock = new THREE.Mesh(new THREE.ConeGeometry(1, layer.h, 6), shade);",
                                         "const rock = rock;")):
            with self.subTest(incorrect=incorrect), self.assertRaises(UnsupportedScene):
                compile_scene(incorrect)

    def test_bounded_coordinate_tables_and_callback_index(self):
        body = """const rows = [[3, 1], [2, -2]];
        rows.forEach(([x,z], i) => {
            const shape = new THREE.Mesh(new THREE.OctahedronGeometry(1,0),
                new THREE.MeshBasicMaterial({color:0x8acccc}));
            shape.position.set(x, i % 2 === 0 ? 1 : 3, z > 0 ? z : -z);
            scene.add(shape);
        });"""
        graph = inspect_scene(compile_scene(module(body)))
        positions = [n["inputs"][1:] for n in graph["nodes"] if n["primitive"]=="position.set"]
        self.assertEqual(positions, [[3,1,1], [2,3,2]])
        for bad in (body.replace("[2, -2]", "[2]"), body.replace("z], i", "z], i, rest"),
                    body.replace("3, 1", "3, {}"), body.replace("1,0)", "1,8)"),
                    body.replace("x,z", "x,x"), body.replace("x,z", "x,,z"),
                    body.replace("3, 1", "3,,1")):
            with self.subTest(bad=bad), self.assertRaises(UnsupportedScene):
                compile_scene(module(bad))

    def test_mesh_clone_shares_geometry_material_and_copies_only_preceding_local_state(self):
        source = module("""
          const geom = new THREE.BoxGeometry();
          const paint = new THREE.MeshStandardMaterial({color: 0x328844});
          const post = new THREE.Mesh(geom, paint);
          post.position.set(3, 0.8, 0.5);
          post.castShadow = true;
          scene.add(post);
          const copy = post.clone();
          post.position.x = 9;
          copy.position.z = -0.5;
          scene.add(copy);
        """)
        graph = compile_scene(source)
        view = inspect_scene(graph)
        first, clone = view["ports"]
        self.assertEqual(first["material_id"], clone["material_id"])
        ids = [first["mesh_id"], clone["mesh_id"]]
        self.assertEqual(view["nodes"][ids[0]]["inputs"], view["nodes"][ids[1]]["inputs"])
        def edits(index):
            return [(n["primitive"], n["inputs"][1:]) for n in view["nodes"]
                    if n["inputs"] and n["inputs"][0] == {"ref": index}]
        self.assertEqual(edits(ids[1]), [("position.set", [3, 0.8, 0.5]),
                                        ("castShadow", [True]), ("position.z", [-0.5])])
        for mutation in ("const k = scene.clone();", "post.lookAt(1,2,3); const k = post.clone();"):
            with self.subTest(mutation=mutation), self.assertRaises(UnsupportedScene):
                compile_scene(source.replace("const copy = post.clone();", mutation))

    def test_override_modifies_only_one_material_line_and_leaves_source_graph_immutable(self):
        ports = {p["object"]: p for p in material_meshes(self.studio)}
        original = emit_scene(self.studio).splitlines()
        edited = emit_scene(self.studio, {ports["ring"]["material_id"]:0x44ee8a}).splitlines()
        delta = [(a,b) for a,b in zip(original, edited) if a != b]
        self.assertEqual(len(delta), 1)
        a,b = delta[0]
        self.assertEqual(a.replace(str(ports["ring"]["color"]),str(0x44ee8a)),b)
        self.assertEqual(emit_scene(self.studio).splitlines(),original)

    def test_shared_ownership_hidden_mesh_and_edits_after_scene_add(self):
        packed = compile_scene(module(MESHES))
        graph = inspect_scene(packed)
        rows = graph["ports"]
        self.assertEqual([r["object"] for r in rows],["a","b"])
        self.assertEqual(rows[0]["material_id"],rows[1]["material_id"])
        self.assertTrue(any(e["role"]=="final_object_state" and
                            graph["nodes"][e["from"]]["primitive"]=="position.set"
                            for e in graph["edges"]))
        mats = [n["id"] for n in graph["nodes"] if n["kind"]=="material"]
        with self.assertRaises(UnsupportedScene):
            emit_scene(packed,{next(k for k in mats if k!=rows[0]["material_id"]):0})

    def test_rejects_invalid_ports_and_corrupt_or_trailing_payloads(self):
        port = material_meshes(self.studio)[0]["material_id"]
        for overrides in ({port:-1}, {port:0x1000000}, {port:True}, {0:0xff}, {True:0}):
            with self.subTest(overrides=overrides), self.assertRaises(UnsupportedScene):
                emit_scene(self.studio, overrides)
        for data in (b"", self.studio[:-1], self.studio + b"X", b"never" + self.studio[5:]):
            with self.assertRaises(UnsupportedScene):
                emit_scene(data)

    def test_unsupported_effects_unbounded_loops_and_oversized_render_work_abstain(self):
        for source in (
            "import unused from './other.js';" + module(""),
            module("const value = Date.now();"),
            module("const value = Math.random();"),
            module("const image = new THREE.TextureLoader();"),
            module("while(false){}"),
            module("for(let i=0;i<65;i++){const g=new THREE.Group();}"),
            module("const geom = new THREE.SphereGeometry(2,10000,10000);"),
            module("const g = new THREE.Group(); g.add(g);"),
            module("const geom = new THREE.BoxGeometry(); geom.position.x=1;"),
            module("let index=2; index += 3;"),
            module("const k = new THREE.MeshBasicMaterial({side:'arbitrary'});")
        ):
            with self.subTest(source=source), self.assertRaises(UnsupportedScene):
                compile_scene(source)

    @unittest.skipUnless(os.environ.get("ANPM_SCENE_RENDER_VERIFY")=="1", "opt-in isolated PNG comparison")
    def test_original_and_compiled_pngs_agree_byte_for_byte_at_1024x768(self):
        for directory, program in [(STUDIO,self.studio),(LIGHTHOUSE,self.lighthouse)]:
            with self.subTest(directory=directory.name), tempfile.TemporaryDirectory() as temp:
                path = Path(temp)/"scene.mjs"
                path.write_text(emit_scene(program))
                result = subprocess.run([sys.executable,str(BASE/"sandbox.py"),"--scene",str(path),
                                         "--out",temp],capture_output=True,text=True,timeout=35)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                self.assertEqual(hashlib.sha256((Path(temp)/"scene.png").read_bytes()).digest(),
                                 hashlib.sha256((directory/"scene.png").read_bytes()).digest())


if __name__ == "__main__":
    unittest.main()
