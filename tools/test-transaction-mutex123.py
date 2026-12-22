"""Simulated device operations using independent processes and real flock."""
import fcntl
import multiprocessing
from pathlib import Path
import tempfile
import unittest


def operation(root, expected, action, control, transport=None, begin=False):
    if transport is not None:
        control.send("receiving")
        try:
            request = transport.recv_bytes()
        except EOFError:
            request = None
        if request != b"request":
            control.send("invalid request")
            return
        try:
            transport.recv_bytes()
        except EOFError:
            control.send("disconnected")
        else:
            control.send("unexpected data")
            return

    journal = root / "journal"
    with (root / "mutex").open("rb") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            control.send("busy")
            fcntl.flock(lock, fcntl.LOCK_EX)
        if begin:
            if journal.exists():
                control.send("stale")
                return
            try:
                (root / "accepted" / expected).touch(mode=0o600, exist_ok=False)
            except FileExistsError:
                control.send("stale")
                return
            except OSError:
                control.send("admission failed")
                return
            journal.write_text(expected)
        elif not journal.exists() or journal.read_text() != expected:
            control.send("stale")
            return
        retire = False
        if transport is not None:
            control.send("writing")
            retire = control.recv() == "retire"
        effect = root / action
        try:
            effect.touch()
        except OSError:
            control.send("action failed")
            return
        if retire:
            control.send("applied")
            if control.recv() != "verify" or not effect.is_file():
                control.send("verification failed")
                return
            journal.unlink()
        control.send("done")


class MutexTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        (self.root / "accepted").mkdir(mode=0o700)
        (self.root / "mutex").touch()
        self.ctx = multiprocessing.get_context("spawn")

    def connect_writer(self):
        self.client, remote = self.ctx.Pipe()
        self.addCleanup(self.client.close)
        self.writer, self.control = self.start("writer", remote, begin=True)
        remote.close()
        self.expect(self.control, "receiving")

    def start_writer(self):
        self.connect_writer()
        self.client.send_bytes(b"request")
        self.client.close()
        self.expect(self.control, "disconnected")
        self.expect(self.control, "writing")

    def start(self, action, transport=None, *, begin=False, owner="owner-A"):
        observer, worker = self.ctx.Pipe()
        process = self.ctx.Process(target=operation, args=(
            self.root, owner, action, worker, transport, begin))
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
        self.start_writer()
        waiter, channel = self.start("staging")
        self.expect(channel, "busy")
        self.control.send("retire")
        self.expect(self.control, "applied")
        self.control.send("verify")
        self.expect(self.control, "done")
        self.expect(channel, "stale")
        waiter.join(5)
        self.assertEqual(waiter.exitcode, 0)
        self.assertTrue((self.root / "writer").exists())
        self.assertFalse((self.root / "staging").exists())

    def test_duplicate_begin_waiting_for_retirement(self):
        self.start_writer()
        _, duplicate = self.start("duplicate", begin=True)
        self.expect(duplicate, "busy")
        self.control.send("retire")
        self.expect(self.control, "applied")
        self.control.send("verify")
        self.expect(self.control, "done")
        self.expect(duplicate, "stale")
        self.assertFalse((self.root / "journal").exists())
        self.assertFalse((self.root / "duplicate").exists())

        _, fresh = self.start("fresh", begin=True, owner="owner-B")
        self.expect(fresh, "done")
        self.assertEqual((self.root / "journal").read_text(), "owner-B")

    def test_admission_store_failure_prevents_begin(self):
        (self.root / "accepted").rmdir()
        _, channel = self.start("fresh", begin=True)
        self.expect(channel, "admission failed")
        self.assertFalse((self.root / "journal").exists())
        self.assertFalse((self.root / "fresh").exists())

    def test_wrong_request_is_rejected(self):
        self.connect_writer()
        self.client.send_bytes(b"wrong")
        self.expect(self.control, "invalid request")
        self.assertFalse((self.root / "writer").exists())
        self.assertFalse((self.root / "journal").exists())
        self.assertFalse((self.root / "accepted" / "owner-A").exists())
        _, retry = self.start("retry", begin=True)
        self.expect(retry, "done")

    def test_unfinished_request_leaves_mutex_available(self):
        self.connect_writer()
        self.client.send_bytes(b"request")
        _, fresh = self.start("fresh", begin=True, owner="owner-B")
        self.expect(fresh, "done")
        self.client.send_bytes(b"extra")
        self.expect(self.control, "unexpected data")
        self.assertEqual((self.root / "journal").read_text(), "owner-B")
        self.assertFalse((self.root / "accepted" / "owner-A").exists())

    def test_failed_effect_preserves_journal(self):
        self.start_writer()
        (self.root / "writer").symlink_to(self.root / "missing" / "file")
        self.control.send("retire")
        self.expect(self.control, "action failed")
        self.assertEqual((self.root / "journal").read_text(), "owner-A")

    def test_failed_verification_preserves_journal(self):
        self.start_writer()
        (self.root / "writer").mkdir()
        self.control.send("retire")
        self.expect(self.control, "applied")
        self.control.send("verify")
        self.expect(self.control, "verification failed")
        self.assertEqual((self.root / "journal").read_text(), "owner-A")

    def test_death_before_verification_allows_recovery(self):
        self.start_writer()
        self.control.send("retire")
        self.expect(self.control, "applied")
        self.assertTrue((self.root / "writer").is_file())
        _, recovery = self.start("recovery")
        self.expect(recovery, "busy")
        self.writer.kill()
        self.writer.join(5)
        self.assertLess(self.writer.exitcode, 0)
        self.expect(recovery, "done")

    def test_recovery_after_disconnected_writer_dies(self):
        self.start_writer()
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
