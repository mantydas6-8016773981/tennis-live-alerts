import io
import json
import os
import unittest
import urllib.error
from unittest.mock import patch

from skyfair247_alert import telegram_send


class TelegramDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {
            "TELEGRAM_BOT_TOKEN": "test-token",
            "TELEGRAM_CHAT_ID": "test-chat",
        })
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_transient_network_failure_is_retried_before_success(self):
        success = io.BytesIO(json.dumps({"ok": True, "result": {"message_id": 1}}).encode())
        with patch("skyfair247_alert.urllib.request.urlopen",
                   side_effect=[urllib.error.URLError("temporary"), success]) as send:
            with patch("skyfair247_alert.time.sleep"):
                self.assertTrue(telegram_send("test alert", retries=1))
        self.assertEqual(send.call_count, 2)

    def test_permanent_telegram_rejection_is_not_retried(self):
        response = io.BytesIO(json.dumps({"ok": False, "description": "chat not found"}).encode())
        with patch("skyfair247_alert.urllib.request.urlopen", return_value=response) as send:
            with self.assertRaises(RuntimeError):
                telegram_send("test alert", retries=3)
        self.assertEqual(send.call_count, 1)


if __name__ == "__main__":
    unittest.main()
