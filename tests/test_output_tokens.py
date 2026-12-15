"""Visible-output token equivalents use a verified local Inkling tokenizer."""
from contextlib import closing
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import moc_output_tokens as t


class AnswerThroughput(unittest.TestCase):
    def test_exact_visible_bytes_sent_after_checking_checkpoint(self):
        seen = []
        def open_request(req, timeout):
            if isinstance(req, str):
                seen.append(req)
                return closing(BytesIO(json.dumps({"model_alias":t.ALIAS, "model_path":str(t.MODEL)}).encode()))
            self.assertEqual(req.full_url, "http://127.0.0.1:18769/tokenize")
            seen.append(json.loads(req.data))
            return closing(BytesIO(b'{"tokens":[80378,153620,37,198]}'))
        with patch.dict(os.environ, ANPM_NATIVE_URL="http://127.0.0.1:18769", ANPM_INKLING_MODEL=str(t.MODEL)), \
             patch.object(t, "build_opener") as opener:
            opener.return_value.open.side_effect = open_request
            result = t.answer_equivalent("401 °F\n", 20)
        self.assertEqual(seen, ["http://127.0.0.1:18769/props",
                                {"content":"401 °F\n", "add_special":False, "parse_special":False}])
        self.assertEqual(result, dict(tokens=4, rate=200.0, error=None))

    def test_wrong_model_never_receives_answer(self):
        with patch.object(t, "build_opener") as opener, patch.object(t, "_offline_ids", return_value=[101]):
            opener.return_value.open.return_value = closing(BytesIO(b'{"model_alias":"other","model_path":"/other"}'))
            self.assertEqual(t.answer_equivalent("private visible answer", 25)["rate"], 40)
            self.assertEqual(opener.return_value.open.call_count, 1)

    def test_remote_url_skipped_and_failure_reported(self):
        with patch.dict(os.environ, ANPM_NATIVE_URL="http://198.51.100.7"), \
             patch.object(t, "build_opener") as opener, patch.object(t, "_offline_ids", side_effect=FileNotFoundError("missing GGUF")):
            result = t.answer_equivalent("answer", 20)
            self.assertIsNone(result["rate"])
            self.assertIsNone(result["tokens"])
            self.assertIn("missing GGUF", result["error"])
            opener.assert_not_called()

    def test_unavailable_or_zero_time_is_explicit(self):
        with patch.object(t, "_server_ids", return_value=[1, 2]):
            for elapsed in (0, -1, None, float("nan"), float("inf")):
                with self.subTest(elapsed=elapsed):
                    row = t.answer_equivalent("answer", elapsed)
                    self.assertEqual(row["tokens"], 2)
                    self.assertIsNone(row["rate"])
                    self.assertTrue(row["error"])

    @unittest.skipUnless(t.MODEL.is_file() and
        (t.DATA / "build/llama.cpp-b12622-cpu/bin/llama-tokenize").is_file(), "local Inkling GGUF and CPU tokenizer required")
    def test_pinned_offline_vocabulary_matches_reference_ids(self):
        # These exact IDs were independently recorded with the running 8 GB /tokenize endpoint.
        for text, ids in (("", []), ("401 °F\n", [80378,153620,37,198]), (r"\n", [59,77]),
                          ("\x00", [188]), ("<|endoftext|>", [27,91,406,277,911,91,29])):
            with self.subTest(text=text):
                self.assertEqual(t._offline_ids(text, t.MODEL), ids)


if __name__ == "__main__":
    unittest.main()
