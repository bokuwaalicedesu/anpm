"""Local HTTP fixtures exercise resume and byte integrity without fetching research corpora."""

from contextlib import contextmanager
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import phase3_sources as source

DATA = bytes(range(256)) * 4


@contextmanager
def serving(*, first_short=False, incorrect_range=False):
    starts = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            m = re.fullmatch(r"bytes=(\d+)-(\d+)", self.headers["Range"])
            a, b = map(int, m.groups())
            starts.append(a)
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {a + int(incorrect_range)}-{b}/{len(DATA)}")
            self.end_headers()
            self.wfile.write(DATA[a : a + 13] if first_short and len(starts) == 1 else DATA[a : b + 1])

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/source", starts
    finally:
        server.shutdown()
        worker.join()
        server.server_close()


class DownloadTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.guard = Mock(error=None)
        for name, value in (("SEGMENT", 256), ("free_bytes", lambda _: 10 * 1024**3)):
            p = patch.object(source, name, value)
            p.start()
            self.addCleanup(p.stop)
        sleep = patch.object(source.time, "sleep", lambda _: None)
        sleep.start()
        self.addCleanup(sleep.stop)

    def row(self, url, data=DATA):
        return dict(
            dataset="test",
            path="some/test.parquet",
            url=url,
            bytes=len(DATA),
            sha256=sha256(data).hexdigest(),
        )

    def test_resume_after_truncated_download_and_idempotent_retry(self):
        with serving(first_short=True) as (url, starts):
            row = self.row(url)
            self.assertEqual("downloaded-and-verified", source.fetch(self.root, row, self.guard)["status"])
            self.assertEqual([0, 13, 269, 525, 781], starts)
            self.assertEqual("verified-existing", source.fetch(self.root, row, self.guard)["status"])
            self.assertEqual(5, len(starts))
        self.assertEqual(DATA, (self.root / "test/some/test.parquet").read_bytes())

    def test_bad_range_preserves_valid_prefix(self):
        with serving(incorrect_range=True) as (url, starts):
            row = self.row(url)
            target = source.safe_path(self.root, row)
            target.parent.mkdir(parents=True)
            partial = target.with_name(target.name + ".part")
            partial.write_bytes(DATA[:101])
            with self.assertRaisesRegex(ValueError, "Content-Range"):
                source.fetch(self.root, row, self.guard)
            self.assertEqual([101], starts)
            self.assertEqual(DATA[:101], partial.read_bytes())
            self.assertFalse(target.exists())

    def test_corrupt_finished_file_is_never_silently_replaced(self):
        target = self.root / "test/some/test.parquet"
        target.parent.mkdir(parents=True)
        target.write_bytes(b"wrong")
        with self.assertRaisesRegex(ValueError, "Existing source differs"):
            source.fetch(self.root, self.row("http://unused.invalid"), self.guard)
        self.assertEqual(b"wrong", target.read_bytes())

    def test_preexisting_bad_partial_is_retried_from_zero(self):
        with serving() as (url, starts):
            row = self.row(url)
            target = source.safe_path(self.root, row)
            target.parent.mkdir(parents=True)
            target.with_name(target.name + ".part").write_bytes(b"x" * 27)
            source.fetch(self.root, row, self.guard)
        self.assertEqual([27, 283, 539, 795, 0, 256, 512, 768], starts)
        self.assertEqual(DATA, target.read_bytes())

    def test_verified_manifest_and_safe_paths(self):
        manifest = source.read_manifest()
        self.assertEqual(14, len(manifest["files"]))
        self.assertEqual(5918939397, sum(r["bytes"] for r in manifest["files"]))
        self.assertEqual(7, len({r["component"] for r in manifest["files"] if r["dataset"] == "smoltalk"}))
        with self.assertRaises(ValueError):
            source.safe_path(self.root, dict(dataset="test", path="../escape"))
