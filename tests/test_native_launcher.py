"""Native observer dimensions and TCP checks used on real service restarts."""
from pathlib import Path
import socket
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import inkling


class NativeLauncherTests(unittest.TestCase):
    def test_native_context_default_is_specific_and_overridable(self):
        for args, expected in ((["serve", "--native-observer"], 4096),
                               (["serve", "--native-observer", "--ctx-size", "2048"], 2048),
                               (["serve"], 2048), (["smoke"], 512)):
            with self.subTest(args=args), patch.object(sys, "argv", ["inkling.py", *args]):
                self.assertEqual(inkling.cli().ctx_size, expected)

    def test_restart_probe_rejects_live_listener_and_reuses_its_closed_port(self):
        with socket.socket() as listener:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            address = listener.getsockname()
            with self.assertRaises(OSError):
                inkling.free_port(address[1])
            with socket.create_connection(address) as client:
                connection, _ = listener.accept()
                with connection:
                    connection.shutdown(socket.SHUT_WR)
                    self.assertEqual(client.recv(1), b"")
        self.assertEqual(inkling.free_port(address[1]), address[1])
