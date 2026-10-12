import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from dfs_live import parse_force


class ParseTests(unittest.TestCase):
    def test_actual_agx_packets(self):
        packets = [(b"T: + 1.8 N\r\n", 1.8),
                   (b"T: + 1.9 N\r\n", 1.9),
                   (b"T: + 1.9 N\r\n", 1.9)]
        for packet, value in packets:
            got = parse_force(packet)
            self.assertTrue(got["valid"])
            self.assertEqual(got["channel"], "T")
            self.assertEqual(got["unit"], "N")
            self.assertEqual(got["value"], value)

    def test_negative_number(self):
        self.assertEqual(parse_force(b"C: - 2.5 N")["value"], -2.5)

    def test_preserves_native_units(self):
        self.assertEqual(parse_force(b"T: + 0.75 lbf")["unit"], "lbf")

    def test_unknown_reply_not_fabricated(self):
        for raw in [b"", b"ERROR", b"unrecognized packet", b"T: 1e99 N"]:
            self.assertFalse(parse_force(raw)["valid"])


if __name__ == "__main__":
    unittest.main()
