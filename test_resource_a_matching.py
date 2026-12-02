import unittest
import io
import json
import urllib.error
from unittest.mock import patch
from types import SimpleNamespace
from skyfair247_alert import find_watchlist_match, telegram_send


class ResourceAMatchingTests(unittest.TestCase):
    def test_short_initial_and_diacritic_name_match(self):
        watchlist = [{
            "match_id": "m1", "player1": "Mathys Braun", "player2": "Joao Fonseca",
            "tournament_name": "ATP Test"
        }]
        source = SimpleNamespace(player1="João Fonseca", player2="M. Braun", tournament_name="ATP Test")
        self.assertEqual(find_watchlist_match(source, watchlist)["match_id"], "m1")

    def test_ambiguous_short_name_keeps_both_matches_unmatched(self):
        watchlist = [
            {"match_id": "m1", "player1": "Alex Smith", "player2": "Player One", "tournament_name": "ATP Test"},
            {"match_id": "m2", "player1": "Andrew Smith", "player2": "Player One", "tournament_name": "ATP Test"},
        ]
        source = SimpleNamespace(player1="A. Smith", player2="Player One", tournament_name="ATP Test")
        self.assertIsNone(find_watchlist_match(source, watchlist))


    def test_telegram_send_retries_transient_network_failure(self):
        class Response(io.BytesIO):
            def __enter__(self):
                return self
            def __exit__(self, *args):
                self.close()

        success = Response(b'{"ok": true, "result": {"message_id": 42}}')
        with patch("skyfair247_alert.os.environ", {
            "TELEGRAM_BOT_TOKEN": "test-token",
            "TELEGRAM_CHAT_ID": "12345",
        }):
            with patch("skyfair247_alert.urllib.request.urlopen",
                       side_effect=[urllib.error.URLError("temporary"), success]) as send:
                with patch("skyfair247_alert.time.sleep"):
                    self.assertTrue(telegram_send("test message", retries=1))
        self.assertEqual(send.call_count, 2)

    def test_telegram_send_does_not_retry_permanent_api_rejection(self):
        class Response(io.BytesIO):
            def __enter__(self):
                return self
            def __exit__(self, *args):
                self.close()

        rejected = Response(b'{"ok": false, "description": "chat not found"}')
        with patch("skyfair247_alert.os.environ", {
            "TELEGRAM_BOT_TOKEN": "test-token",
            "TELEGRAM_CHAT_ID": "12345",
        }):
            with patch("skyfair247_alert.urllib.request.urlopen", return_value=rejected) as send:
                with self.assertRaises(RuntimeError):
                    telegram_send("test message", retries=2)
        self.assertEqual(send.call_count, 1)

if __name__ == "__main__":
    unittest.main()
