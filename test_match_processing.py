import tempfile
import unittest
from pathlib import Path

from match_processing import archive_incoming_batch, compile_match_outputs, load_resource_matches


class MatchProcessingTests(unittest.TestCase):
    def test_outputs_have_identical_match_ids_and_different_resource_schemas(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            master = root / "Matches.txt"
            master.write_text("=== Event Alpha ===\nPlayer One | Player Two\n=== Event Beta ===\nPlayer Three | Player Four\n", encoding="utf-8")
            import match_processing
            old_a, old_b = match_processing.ALERT_OUTPUT, match_processing.CLEANUP_OUTPUT
            try:
                match_processing.ALERT_OUTPUT = root / "resource_a.json"
                match_processing.CLEANUP_OUTPUT = root / "resource_b.json"
                a, b = compile_match_outputs(master)
                self.assertEqual([x["match_id"] for x in a["matches"]],
                                 [x["match_id"] for x in b["matches"]])
                self.assertEqual([x["player1"] for x in a["matches"]],
                                 [x["competitor_a"] for x in b["matches"]])
                self.assertIn("alert_rule", a["matches"][0])
                self.assertIn("removal_rule", b["matches"][0])
                self.assertEqual(a["matches"][0]["alert_rule"]["event"], "bo3_final_winner")
                self.assertEqual(a["matches"][0]["alert_rule"]["terminal_set_scores"], [[2, 0], [0, 2], [2, 1], [1, 2]])
                self.assertTrue(a["matches"][0]["alert_rule"]["one_set_each_is_not_final"])
                self.assertEqual(b["matches"][0]["removal_rule"]["source"], "resource_a_final_results")
                self.assertTrue(b["matches"][0]["removal_rule"]["source_publishes_final_score"])
                self.assertEqual(a["provider"], "skyfair247")
                self.assertEqual(b["provider"], "skyfair247")
                self.assertEqual(a["matches"][0]["provider"], "skyfair247")
                self.assertEqual(b["matches"][0]["provider"], "skyfair247")
                self.assertEqual(len(load_resource_matches("alert", master)), 2)
                self.assertEqual(len(load_resource_matches("cleanup", master)), 2)
            finally:
                match_processing.ALERT_OUTPUT, match_processing.CLEANUP_OUTPUT = old_a, old_b

    def test_incoming_batch_is_archived_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as tmp:
            import match_processing
            old = match_processing.INCOMING
            try:
                match_processing.INCOMING = Path(tmp) / "incoming" / "batches"
                raw = "# today's batch\nPlayer One | Player Two\n"
                path = archive_incoming_batch(raw)
                self.assertEqual(path.read_text(encoding="utf-8"), raw)
                self.assertEqual(archive_incoming_batch(raw), path)
            finally:
                match_processing.INCOMING = old

    def test_duplicate_master_pairs_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            master = Path(tmp) / "Matches.txt"
            master.write_text("Player One | Player Two\nPlayer Two | Player One\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                compile_match_outputs(master)

    def test_tournament_rows_compile_into_grouped_distinct_provider_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            master = root / "Matches.txt"
            master.write_text(
                "=== ITF M25 Antalya ===\n"
                "Player One | Player Two\n"
                "ATP Challenger Temuco | Player One | Player Two\n"
                "Tournament Name | Player One | Player Two\n",
                encoding="utf-8",
            )
            import match_processing
            old_a, old_b = match_processing.ALERT_OUTPUT, match_processing.CLEANUP_OUTPUT
            try:
                match_processing.ALERT_OUTPUT = root / "resource_a.json"
                match_processing.CLEANUP_OUTPUT = root / "resource_b.json"
                a, b = compile_match_outputs(master)
                self.assertEqual(a["match_count"], 2)
                self.assertEqual(a["tournament_groups"], b["tournament_groups"])
                self.assertEqual(
                    [g["tournament_name"] for g in a["tournament_groups"]],
                    ["ATP Challenger Temuco", "ITF M25 Antalya"],
                )
                self.assertTrue(all(m["tournament_group"] == m["tournament_name"] for m in a["matches"]))
                self.assertTrue(all(m["tournament_group"] == m["tournament_name"] for m in b["matches"]))
                self.assertEqual(
                    [m["tournament_name"] for m in a["matches"]],
                    ["ITF M25 Antalya", "ATP Challenger Temuco"],
                )
                self.assertNotEqual(a["matches"][0]["match_id"], a["matches"][1]["match_id"])
                self.assertEqual(a["matches"][0]["lookup"]["tournament_name"], "ITF M25 Antalya")
                self.assertEqual(b["matches"][1]["lookup"]["tournament_name"], "ATP Challenger Temuco")
                self.assertEqual(len(load_resource_matches("alert", master)), 2)
                self.assertEqual(len(load_resource_matches("cleanup", master)), 2)
            finally:
                match_processing.ALERT_OUTPUT, match_processing.CLEANUP_OUTPUT = old_a, old_b

    def test_legacy_rows_without_tournament_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            master = Path(tmp) / "Matches.txt"
            master.write_text("Player One | Player Two\\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "lack tournament labels"):
                compile_match_outputs(master)


if __name__ == "__main__":
    unittest.main()

# This suite is also the gate for the Skyfair247 resource compilation workflow.
