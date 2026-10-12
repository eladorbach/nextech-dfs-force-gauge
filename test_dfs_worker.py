import argparse, json, pathlib, tempfile, unittest
from unittest.mock import patch
import dfs_worker as g

P=pathlib.Path(__file__).with_name("protocol.json")

class TestReader(unittest.TestCase):
    def setUp(self):
        self.p=g.profile_load(P)
    def test_valid_identity_not_generic_serial(self):
        self.assertTrue(g.matched(b"MODEL: DFS  CAPACITY: 500 N",self.p))
        self.assertTrue(g.matched(b"Nextech DFS500",self.p))
        self.assertFalse(g.matched(b"FT232R USB UART",self.p))
        self.assertFalse(g.matched(b"Grbl 1.1",self.p))
        self.assertFalse(g.matched(b"",self.p))
    def test_protocol_readonly(self):
        self.assertEqual(self.p["baud_candidates"],[38400])
        self.assertEqual(self.p["commands"]["identify"],"!")
        self.assertEqual(set(self.p["read_only_modes"]),{"live","peak_tension","peak_compression","memory"})
        self.assertTrue({"z","r","m","u"}.isdisjoint(self.p["commands"].values()))
    def test_port_selection_is_runtime(self):
        with patch("dfs_worker.glob.glob",side_effect=lambda pat:["/dev/ttyUSB9"] if pat.endswith("ttyUSB*") else []), patch("dfs_worker.os.path.realpath",return_value="/dev/ttyUSB9"), patch("dfs_worker.os.path.exists",return_value=True):
            self.assertEqual(g.ports(),["/dev/ttyUSB9"])
    def test_reject_multiple_ports_before_any_probe(self):
        with patch("dfs_worker.ports",return_value=["/dev/ttyUSB7","/dev/ttyUSB8"]), patch("dfs_worker.Link") as link:
            with self.assertRaisesRegex(RuntimeError,"multiple ports"):g.identify(self.p)
            link.assert_not_called()
    def test_no_data_read_on_unverified_gauge(self):
        class FakeLink:
            def __init__(self,*args):pass
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def query(self,*args):return b"",b"Marlin 1.1.9"
        with patch("dfs_worker.ports",return_value=["/dev/ttyUSB7"]), patch("dfs_worker.Link",FakeLink):
            with self.assertRaisesRegex(RuntimeError,"identity not verified"):g.identify(self.p)
    def test_reject_bad_protocol(self):
        with tempfile.TemporaryDirectory() as d:
            path=pathlib.Path(d)/"p.json"
            path.write_text(json.dumps({"schema":"invalid"}))
            with self.assertRaises(ValueError):g.profile_load(path)

class TestHardware(unittest.TestCase):
    def test_connected_gauge_capture(self):
        args=argparse.Namespace(port=None,mode="live",count=3,interval=0.08,output=tempfile.mkdtemp(prefix="dfs500-live-"))
        g.run(g.profile_load(P),args)
        samples=list(pathlib.Path(args.output).glob("*.jsonl"))
        self.assertEqual(len(samples),1)
        records=[json.loads(line) for line in samples[0].read_text().splitlines()]
        self.assertEqual(len(records),3)
        self.assertTrue(any(row["bytes"]>0 for row in records),"gauge replied to identity but not live query")
