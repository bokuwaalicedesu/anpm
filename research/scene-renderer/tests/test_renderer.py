"""Functional checks against the real jailed CLI and its independently decoded Chromium PNG."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

MODULE = Path(__file__).resolve().parents[1]

def render(source, *args):
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp)
        module = path / 'generated.mjs'
        module.write_text(source)
        completed = subprocess.run([sys.executable, str(MODULE / 'sandbox.py'), '--scene', str(module),
            '--out', str(path), *args], capture_output=True, text=True, timeout=40)
        report = json.loads((path / 'renderer.json').read_text())
        png = (path / 'scene.png').read_bytes() if (path / 'scene.png').exists() else None
        return completed.returncode, report, png


class HeadlessSceneTests(unittest.TestCase):
    def test_procedural_texture_and_actual_pixels(self):
        source = """export function createScene(T) {
            const scene = new T.Scene(), camera = new T.PerspectiveCamera(40, 4/3, 0.1, 10);
            const canvas = document.createElement('canvas');
            canvas.width = canvas.height = 8;
            const ctx = canvas.getContext('2d'); ctx.fillStyle = 'red'; ctx.fillRect(0, 0, 4, 8);
            ctx.fillStyle = 'blue'; ctx.fillRect(4, 0, 4, 8);
            const surface = new T.MeshBasicMaterial({map:new T.CanvasTexture(canvas)});
            scene.add(new T.Mesh(new T.BoxGeometry(), surface));
            camera.position.set(1,1,3); camera.lookAt(0,0,0); return {scene,camera};
        }"""
        code, r, png = render(source)
        self.assertEqual(code, 0, r)
        self.assertEqual(r['backend'], 'software')
        self.assertIn('WebGL 2', r['webgl']['version'])
        self.assertTrue(r['webgl']['antialias'] and r['shadows'])
        self.assertEqual(r['scene']['meshes'], 1)
        self.assertEqual(png[:8], b'\x89PNG\r\n\x1a\n')
        self.assertEqual(struct.unpack('>II', png[16:24]), (1024,768))
        self.assertGreater(r['pixels']['pixels_different_from_corner'], 1000)

    def test_uniform_capture(self):
        source = 'export function createScene(T){return {scene:new T.Scene(),camera:new T.PerspectiveCamera()}}'
        code,r,png = render(source, '--width','96','--height','72')
        self.assertNotEqual(code,0)
        self.assertEqual(r['status'],'uniform_image')
        self.assertTrue(r['pixels']['uniform'])
        self.assertEqual(r['pixels']['total'],96*72)

    def test_wrong_contract_and_syntax_errors(self):
        for source, stage in [('export const value=4','contract_error'),
                             ('export function createScene(){return {scene:{isScene:true},camera:{isCamera:true}}}','contract_error'),
                             ('export function createScene(', 'module_load_error'),
                             ("export function createScene(){throw Error('intentional')}","create_scene_error")]:
            with self.subTest(stage=stage):
                code, r, png = render(source,'--width','48','--height','32')
                self.assertNotEqual(code,0)
                self.assertEqual(r['status'],stage,r)
                self.assertTrue(r['javascript_errors'])
                self.assertIsNone(png)

    def test_shader_errors(self):
        source = """export function createScene(T){
            const scene=new T.Scene(), camera=new T.PerspectiveCamera(); camera.position.z=3;
            scene.add(new T.Mesh(new T.BoxGeometry(), new T.ShaderMaterial({vertexShader:'bad GLSL here'})));
            return {scene,camera};
        }"""
        code,r,png = render(source,'--width','48','--height','32')
        self.assertNotEqual(code,0)
        self.assertTrue(r['webgl_errors'],r)
        self.assertIsNone(png)

    def test_no_generated_module_network(self):
        source = "import x from 'https://resource.invalid/nope.mjs'; export function createScene(){return x}"
        code, r, png = render(source,'--width','48','--height','32')
        self.assertNotEqual(code,0)
        self.assertEqual(r['status'],'module_load_error')
        self.assertTrue(r['javascript_errors'])
        self.assertIsNone(png)
