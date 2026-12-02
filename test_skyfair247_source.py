import tempfile
import unittest
from pathlib import Path
from skyfair247_source import fetch_board, parse_skyfair_lines, is_deciding_set_started, is_confirmed_finished

class SkyfairSnapshotTests(unittest.TestCase):
    def test_stable_key_does_not_depend_on_row_order(self):
        rows = ["A Player | B Player | live | 1-1 | 6-4,3-6,1-0 | ATP Test",
                "C Player | D Player | active | 0-0 | | WTA Test"]
        self.assertEqual({m.event_key for m in parse_skyfair_lines(rows)},
                         {m.event_key for m in parse_skyfair_lines(list(reversed(rows)))})
    def test_deciding_set_requires_started_third_set_or_explicit_status(self):
        between = parse_skyfair_lines(["A Player | B Player | live | 1-1 | 6-4,3-6 | ATP Test"])[0]
        started = parse_skyfair_lines(["A Player | B Player | live | 1-1 | 6-4,3-6,1-0 | ATP Test"])[0]
        explicit = parse_skyfair_lines(["A Player | B Player | deciding_set | 1-1 | 6-4,3-6 | ATP Test"])[0]
        self.assertFalse(is_deciding_set_started(between))
        self.assertTrue(is_deciding_set_started(started))
        self.assertTrue(is_deciding_set_started(explicit))
    def test_finished_is_explicit(self):
        live = parse_skyfair_lines(["A Player | B Player | live | 1-1 | 6-4,3-6,2-1 | ATP Test"])[0]
        done = parse_skyfair_lines(["A Player | B Player | finished | 2-1 | 6-4,3-6,6-3 | ATP Test"])[0]
        self.assertFalse(is_confirmed_finished(live))
        self.assertTrue(is_confirmed_finished(done))
    def test_missing_snapshot_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(FileNotFoundError):
                fetch_board(Path(folder) / "missing.txt")
    def test_unknown_status_and_duplicate_identity_rejected(self):
        with self.assertRaises(ValueError):
            parse_skyfair_lines(["A Player | B Player | maybe | 1-1 | | ATP Test"])
        with self.assertRaises(ValueError):
            parse_skyfair_lines(["A Player | B Player | live | 1-1 | | ATP Test",
                                 "B Player | A Player | finished | 2-0 | | ATP Test"])
if __name__ == "__main__":
    unittest.main()
