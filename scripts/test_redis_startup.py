"""Check readiness across the interval between a Redis socket bind and listen."""
from pathlib import Path
import runpy
import unittest
from unittest.mock import Mock, patch

replay = runpy.run_path(str(Path(__file__).resolve().parents[1] / "redis/replay.py"))


class Startup(unittest.TestCase):
    def setUp(self):
        self.socket = self.enterContext(patch("socket.socket"))
        self.sleep = self.enterContext(patch("time.sleep"))
        self.child = Mock()
        self.child.poll.return_value = None
        self.client = self.socket.return_value.__enter__.return_value
        self.client.recv.return_value = b"+PONG\r\n"

    def wait(self):
        replay["wait_ready"](self.child, "/tmp/test.sock", "reader")

    def test_creation_then_bind_then_listen(self):
        self.client.connect.side_effect = [FileNotFoundError(), ConnectionRefusedError(), None]
        self.wait()
        self.assertEqual(self.sleep.call_count, 2)
        self.client.sendall.assert_called_once_with(b"*1\r\n$4\r\nPING\r\n")
        self.assertEqual(self.child.poll.call_count, 3)

    def test_exited_process_cannot_pass(self):
        self.child.poll.return_value = 1
        with self.assertRaisesRegex(RuntimeError, "server failed"):
            self.wait()
        self.client.connect.assert_not_called()

    def test_requires_matching_reply(self):
        self.client.recv.return_value = b"-ERR\r\n"
        with self.assertRaisesRegex(RuntimeError, "did not become ready"):
            self.wait()
        self.assertEqual(self.client.recv.call_count, 150)

    def test_permissions_are_not_a_transient_refusal(self):
        self.client.connect.side_effect = PermissionError()
        with self.assertRaises(PermissionError):
            self.wait()
        self.sleep.assert_not_called()


if __name__ == "__main__":
    unittest.main()
