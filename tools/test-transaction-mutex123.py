"""Simulated device operations using independent processes and real flock."""
import fcntl
import multiprocessing
from pathlib import Path
import tempfile
import unittest


def operation(root, expected, action, control, transport=None):
    journal = root / "journal"
    with (root / "mutex").open("rb") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            control.send("busy")
            fcntl.flock(lock, fcntl.LOCK_EX)
        if not journal.exists() or journal.read_text() != expected:
            control.send("stale")
            return
        if transport is not None:
            control.send("writing")
            assert transport.recv_bytes() == b"request"
            try:
                transport.recv_bytes()
            except EOFError:
                control.send("disconnected")
            command = control.recv()
            if command == "retire":
                journal.unlink()
        (root / action).touch()
        control.send("done")


class MutexTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        (self.root / "journal").write_text("owner-A")
        (self.root / "mutex").touch()
        self.ctx = multiprocessing.get_context("spawn")
        self.client, remote = self.ctx.Pipe()
        self.addCleanup(self.client.close)
        self.writer, self.control = self.start("writer", remote)
        remote.close()
        self.expect(self.control, "writing")
        self.client.send_bytes(b"request")

    def start(self, action, transport=None):
        observer, worker = self.ctx.Pipe()
        process = self.ctx.Process(target=operation, args=(
            self.root, "owner-A", action, worker, transport))
        process.start()
        worker.close()
        self.addCleanup(observer.close)

        def cleanup():
            if process.is_alive():
                process.kill()
            process.join(5)
            process.close()

        self.addCleanup(cleanup)
        return process, observer

    def expect(self, channel, message):
        self.assertTrue(channel.poll(5), f"timed out waiting for {message}")
        self.assertEqual(channel.recv(), message)

    def test_waiter_refuses_retired_journal(self):
        waiter, channel = self.start("staging")
        self.expect(channel, "busy")
        self.client.close()
        self.expect(self.control, "disconnected")
        self.control.send("retire")
        self.expect(self.control, "done")
        self.expect(channel, "stale")
        waiter.join(5)
        self.assertEqual(waiter.exitcode, 0)
        self.assertTrue((self.root / "writer").exists())
        self.assertFalse((self.root / "staging").exists())

    def test_recovery_after_disconnected_writer_dies(self):
        self.client.close()
        self.expect(self.control, "disconnected")
        recovery, channel = self.start("recovery")
        self.expect(channel, "busy")
        self.assertFalse((self.root / "recovery").exists())
        self.writer.kill()
        self.writer.join(5)
        self.assertLess(self.writer.exitcode, 0)
        self.expect(channel, "done")
        recovery.join(5)
        self.assertEqual(recovery.exitcode, 0)
        self.assertTrue((self.root / "recovery").exists())
        self.assertFalse((self.root / "writer").exists())


if __name__ == "__main__":
    unittest.main()
