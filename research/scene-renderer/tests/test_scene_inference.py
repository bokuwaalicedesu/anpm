"""Exercise both real scene-harness routes with only the teacher HTTP transport replaced."""
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

MODULE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MODULE))
import generate
import moc_client
import path_native_client as native

SUFFIX = 'export function createScene(THREE){return {scene:new THREE.Scene(),camera:new THREE.PerspectiveCamera()};}'


class SceneInferenceTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.metadata = []
        self.context = 4096
        self.formatted_tokens = 210
        self.opener = Mock()
        self.opener.open.side_effect = lambda *_a, **_k: BytesIO(json.dumps(
            {"default_generation_settings": {"n_ctx": self.context}}).encode())
        self.enterContext(patch.object(native, "build_opener", return_value=self.opener))
        teacher = patch.object(native, '_post', side_effect=self.reply)
        teacher.start()
        self.addCleanup(teacher.stop)

    def reply(self, opener, url, body):
        if url.endswith("/apply-template"):
            self.metadata.append(body)
            return {"prompt": "formatted with template"}, 0.
        if url.endswith("/tokenize"):
            self.assertEqual(body, {"content": "formatted with template", "parse_special": True, "add_special": True})
            return {"tokens": [1]*self.formatted_tokens}, 0.
        self.assertTrue(url.endswith('/v1/chat/completions'))
        self.calls.append(body)
        rendered = ''.join(f"<|message_{m['role']}|>{m['content']}" for m in body['messages'])
        metadata = dict(request_id=body['anpm_request_id'], route='inkling', prompt_ids=[1],
                        prompt_rows=1, decode_rows=1, before=0, after=0, lookup_us=0, record_us=0)
        return dict(choices=[dict(message=dict(content=SUFFIX))], anpm=metadata,
                    __verbose=dict(tokens=[2], stop_type='eos', timings={}, prompt=rendered)), 1.0

    def test_both_render_routes_preserve_suffix_and_requested_budget(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for mode in ('inkling-only', 'anpm-enabled'):
                with self.subTest(mode=mode):
                    out = root / mode
                    before = len(self.calls)
                    receipt = generate.generate('A red cube on a gray surface.', mode, out, 1024, 768,
                                                store=root/'pathways', max_tokens=639)
                    calls = self.calls[before:]
                    self.assertEqual(len(calls), 1)
                    body = calls[0]
                    self.assertEqual(body['max_tokens'], 639)
                    self.assertEqual(body['messages'][-2], dict(role='user', content=(out/'request.txt').read_text()))
                    self.assertEqual(body['messages'][-1], dict(role='assistant', content='\n'))
                    self.assertEqual(body['continue_final_message'], 'content')
                    self.assertIs(body['add_generation_prompt'], False)
                    self.assertIs(body['echo'], False)
                    self.assertEqual(receipt['max_tokens'], 639)
                    self.assertEqual(receipt['assistant_prefix'], '\n')
                    self.assertEqual((out/'completion.txt').read_bytes(), SUFFIX.encode())
                    for file in ('answer.txt', 'scene.mjs'):
                        self.assertEqual((out/file).read_bytes(), b'\n' + SUFFIX.encode())

    def test_auto_and_explicit_ceiling_fit_live_slot_and_template(self):
        with tempfile.TemporaryDirectory() as tmp:
            for i, limit in enumerate((None, 8000)):
                receipt = generate.generate("Render an island", "inkling-only", Path(tmp)/str(i), 1024, 768,
                                            max_tokens=limit)
                self.assertEqual(self.calls[-1]["max_tokens"], 3878)
                self.assertEqual(receipt["token_budget"], dict(requested=limit, effective=3878,
                                 context_size=4096, prompt_tokens=210, reserve=8, sampled=1))
                self.assertEqual(self.metadata[-1]["messages"], self.calls[-1]["messages"])
                self.assertEqual(self.metadata[-1]["continue_final_message"], "content")
            self.context = 2048
            receipt = generate.generate("Render an island", "inkling-only", Path(tmp)/"third", 1024, 768)
            self.assertEqual(receipt["max_tokens"], 1830)

    def test_context_exhausted_and_local_abstention_send_no_generation(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.context = self.formatted_tokens
            with self.assertRaisesRegex(ValueError, "formatted prompt"):
                generate.generate("Render an island", "inkling-only", Path(tmp)/"tight", 1024, 768)
            self.assertFalse(self.calls)
            self.opener.open.reset_mock()
            receipt = generate.generate("Render an island", "anpm-only", Path(tmp)/"local", 1024, 768,
                                        store=Path(tmp)/"store")
            self.assertEqual(receipt["status"], "deferred")
            self.opener.open.assert_not_called()
            self.assertNotIn("token_budget", receipt)

    def test_exact_prompt_scope_and_default_after_exception(self):
        def ask(prompt):
            return native.ask(prompt, save=False, pieces=False)
        original = 'Make a scene'
        with self.assertRaisesRegex(RuntimeError, 'end scope'):
            with native.continue_visible_answer(original, '\n'):
                self.assertEqual(ask(original)['answer'], '\n' + SUFFIX)
                near = ask(original + '.')
                self.assertEqual(near['answer'], SUFFIX)
                self.assertNotIn('assistant_prefix', near)
                raise RuntimeError('end scope')
        plain = ask(original)
        self.assertEqual(plain['answer'], SUFFIX)
        self.assertNotIn('completion_suffix', plain)
        for body in self.calls[-2:]:
            self.assertEqual([m['role'] for m in body['messages']], ['user'])
            self.assertEqual(body['max_tokens'], 256)
            self.assertTrue({'continue_final_message','add_generation_prompt','echo'}.isdisjoint(body))

    def test_default_general_fallback_budget(self):
        with tempfile.TemporaryDirectory() as temp:
            from moc_admission import ram_admission_store
            result = moc_client.ask_moc('Describe the colors of an abstract sculpture.', save=False, grounded=True,
                                        admissions_path=ram_admission_store(Path(temp)))
        self.assertEqual(result['route'], 'inkling')
        # The general text control fits the fully templated request into the
        # slot, leaving the same reserve tested by tests/test_moc_client.py.
        expected = self.context - self.formatted_tokens - 8
        self.assertEqual(self.calls[-1]['max_tokens'], expected)
        budget = result["native"]["token_budget"]
        self.assertIsNone(budget["requested"])
        self.assertEqual((budget["effective"], budget["reserve"]), (expected, 8))
        self.assertEqual([m['role'] for m in self.calls[-1]['messages']], ['system', 'user'])
        self.assertEqual(result['answer'], SUFFIX)
