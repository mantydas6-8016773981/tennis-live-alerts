import io
import json
import os
import unittest
import urllib.error
from unittest.mock import patch

from skyfair247_alert import TelegramDeliveryUnknown, telegram_send, telegram_edit


class TelegramDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {
            "TELEGRAM_BOT_TOKEN": "test-token",
            "TELEGRAM_CHAT_ID": "test-chat",
        })
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_ambiguous_network_failure_is_not_retried(self):
        with patch("skyfair247_alert.urllib.request.urlopen",
                   side_effect=urllib.error.URLError("connection reset")) as send:
            with self.assertRaises(TelegramDeliveryUnknown):
                telegram_send("test alert", retries=3)
        self.assertEqual(send.call_count, 1)

    def test_explicit_telegram_rate_limit_can_be_retried(self):
        rate_limited = urllib.error.HTTPError(
            "https://api.telegram.org", 429, "Too Many Requests",
            {"Content-Type": "application/json"},
            io.BytesIO(json.dumps({
                "ok": False, "description": "Too Many Requests",
                "parameters": {"retry_after": 1}
            }).encode())
        )
        success = io.BytesIO(json.dumps({"ok": True, "result": {"message_id": 2}}).encode())
        with patch("skyfair247_alert.urllib.request.urlopen",
                   side_effect=[rate_limited, success]) as send:
            with patch("skyfair247_alert.time.sleep"):
                self.assertTrue(telegram_send("test alert", retries=1))
        self.assertEqual(send.call_count, 2)

    def test_permanent_telegram_rejection_is_not_retried(self):
        response = urllib.error.HTTPError(
            "https://api.telegram.org", 400, "Bad Request",
            {"Content-Type": "application/json"},
            io.BytesIO(json.dumps({"ok": False, "description": "chat not found"}).encode())
        )
        with patch("skyfair247_alert.urllib.request.urlopen", side_effect=response) as send:
            with self.assertRaises(RuntimeError):
                telegram_send("test alert", retries=3)
        self.assertEqual(send.call_count, 1)


    def test_edit_retries_explicit_telegram_rate_limit(self):
        rate_limited = urllib.error.HTTPError(
            "https://api.telegram.org", 429, "Too Many Requests",
            {"Content-Type": "application/json"},
            io.BytesIO(json.dumps({
                "ok": False, "description": "Too Many Requests",
                "parameters": {"retry_after": 1}
            }).encode())
        )
        success = io.BytesIO(json.dumps({"ok": True, "result": {"message_id": 7}}).encode())
        with patch("skyfair247_alert.urllib.request.urlopen",
                   side_effect=[rate_limited, success]) as edit:
            with patch("skyfair247_alert.time.sleep"):
                self.assertTrue(telegram_edit(7, "updated"))
        self.assertEqual(edit.call_count, 2)

    def test_edit_retries_transient_connection_failure(self):
        success = io.BytesIO(json.dumps({"ok": True, "result": {"message_id": 7}}).encode())
        with patch("skyfair247_alert.urllib.request.urlopen",
                   side_effect=[urllib.error.URLError("connection reset"), success]) as edit:
            with patch("skyfair247_alert.time.sleep"):
                self.assertTrue(telegram_edit(7, "updated"))
        self.assertEqual(edit.call_count, 2)

    def test_edit_retries_telegram_server_error(self):
        server_error = urllib.error.HTTPError(
            "https://api.telegram.org", 503, "Service Unavailable",
            {"Content-Type": "application/json"},
            io.BytesIO(json.dumps({"ok": False, "description": "Service Unavailable"}).encode())
        )
        success = io.BytesIO(json.dumps({"ok": True, "result": {"message_id": 7}}).encode())
        with patch("skyfair247_alert.urllib.request.urlopen",
                   side_effect=[server_error, success]) as edit:
            with patch("skyfair247_alert.time.sleep"):
                self.assertTrue(telegram_edit(7, "updated"))
        self.assertEqual(edit.call_count, 2)

if __name__ == "__main__":
    unittest.main()
