import json
import os
import pathlib
import pty
import tempfile
import threading
import time
import types
import unittest
from unittest import mock
import dfs_worker as w

BASE = pathlib.Path(__file__).parent
P = w.profile_load(BASE / "protocol.json")

class EmulatedGauge:
    def __init__(self, responder):
        self.master, self.slave = pty.openpty()
        self.path = os.ttyname(self.slave)
        self.commands = []
        self.responder = responder
        self.stop = False
        self.thread = threading.Thread(target=self._serve, daemon=True)
    def __enter__(self):
        self.thread.start()
        return self
    def _serve(self):
        while not self.stop:
            try:
                import select
                if not select.select([self.master], [], [], .05)[0]: continue
                raw = os.read(self.master, 4096)
                if not raw: continue
                for b in raw:
                    cmd = chr(b)
                    self.commands.append(cmd)
                    reply = self.responder(cmd)
                    if reply: os.write(self.master, reply)
            except (OSError, ValueError):
                return
    def __exit__(self, *_):
        self.stop = True
        self.thread.join(timeout=2)
        os.close(self.slave)
        os.close(self.master)

class ProtocolTests(unittest.TestCase):
    def test_profile_read_only(self):
        self.assertEqual(P["commands"]["identify"], "!")
        self.assertEqual(P["commands"]["live"], "l")
        self.assertEqual(P["baud_candidates"][0], 38400)
        self.assertFalse(set(P["commands"].values()) & set("mzru"))
        self.assertEqual(set(P["read_only_modes"]), {"live", "peak_tension", "peak_compression", "memory"})
    def test_dynamic_unique_port(self):
        with mock.patch.object(w, "ports", return_value=["/dev/mock1", "/dev/mock2"]):
            with self.assertRaisesRegex(RuntimeError, "multiple ports"):
                w.identify(P)
    def test_wrong_device_rejected_without_measurement(self):
        with EmulatedGauge(lambda c: b"Marlin 1.1.9\r\n" if c == "!" else b"ERR\r\n") as fake:
            with self.assertRaisesRegex(RuntimeError, "identity not verified"):
                w.identify(P, fake.path)
            self.assertEqual(fake.commands, ["!"])
    def test_identity_then_live_and_preserved_samples(self):
        def respond(c):
            return b"MODEL: DFS 500N SERIAL: SAMPLE\r\n" if c == "!" else (b" 12.34 N\r\n" if c == "l" else b"")
        with tempfile.TemporaryDirectory() as temp, EmulatedGauge(respond) as fake:
            args = types.SimpleNamespace(port=fake.path, mode="live", count=3, interval=0, output=temp)
            w.run(P,args)
            files = list(pathlib.Path(temp).glob("*.jsonl"))
            self.assertEqual(len(files),1)
            vals = [json.loads(s) for s in files[0].read_text().splitlines()]
            self.assertEqual([v["raw_text"] for v in vals], ["12.34 N"]*3)
            self.assertEqual(fake.commands, ["!", "l", "l", "l"])
            manifest = json.loads(next(pathlib.Path(temp).glob("*.manifest.json")).read_text())
            self.assertTrue(manifest["complete"])
            self.assertEqual(manifest["samples"],3)
            self.assertIn("DFS",manifest["identity"])

if __name__ == "__main__":
    unittest.main()
