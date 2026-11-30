import json
import tempfile
import unittest
from pathlib import Path

import match_processing


class MatchProcessingTests(unittest.TestCase):
    def test_compiler_creates_two_provider_specific_inputs_with_identical_coverage(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            master = root / "Matches.txt"
            master.write_text("Player One | Player Two\nPlayer Three | Player Four\n", encoding="utf-8")
            original_alert, original_cleanup = match_processing.ALERT_OUTPUT, match_processing.CLEANUP_OUTPUT
            try:
                match_processing.ALERT_OUTPUT = root / "resource_a" / "deciding_set_matches.json"
                match_processing.CLEANUP_OUTPUT = root / "resource_b" / "completed_match_cleanup.json"
                alert, cleanup = match_processing.compile_match_outputs(master)
                self.assertEqual(alert["provider"], "tennisstats247")
                self.assertEqual(cleanup["provider"], "tennisexplorer")
                self.assertEqual(alert["match_count"], cleanup["match_count"])
                self.assertEqual(
                    [m["match_id"] for m in alert["matches"]],
                    [m["match_id"] for m in cleanup["matches"]],
                )
                self.assertEqual(match_processing.load_resource_matches("alert", master)[0]["provider"], "tennisstats247")
                self.assertEqual(match_processing.load_resource_matches("cleanup", master)[0]["provider"], "tennisexplorer")
                cleanup["provider"] = "tennisstats247"
                match_processing.CLEANUP_OUTPUT.write_text(json.dumps(cleanup), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "provider"):
                    match_processing.load_resource_matches("cleanup", master)
            finally:
                match_processing.ALERT_OUTPUT, match_processing.CLEANUP_OUTPUT = original_alert, original_cleanup


if __name__ == "__main__":
    unittest.main()
