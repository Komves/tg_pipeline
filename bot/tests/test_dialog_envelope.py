"""Regression: internal router envelopes must not leak into Telegram."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vesya_models import unwrap_dialog_reply


class DialogEnvelopeTests(unittest.TestCase):
    def test_exact_leak(self):
        joke = 'Путин спрашивает советника: «Как сделать, чтобы люди меньше обсуждали новости?»'
        raw = json.dumps({"intent": "content", "reply": joke}, ensure_ascii=False)
        self.assertEqual(unwrap_dialog_reply(raw), joke)

    def test_fenced_and_nested(self):
        inner = json.dumps({"intent": "chat", "reply": "Ответ."}, ensure_ascii=False)
        outer = json.dumps({"intent": "chat", "reply": inner}, ensure_ascii=False)
        self.assertEqual(unwrap_dialog_reply("```json\n" + outer + "\n```"), "Ответ.")

    def test_plain_and_user_requested_json_preserved(self):
        for value in ("Обычный ответ.", '{"amount": 2990}', '{"intent": "chat", "reply": "example", "custom": 1}'):
            with self.subTest(value=value):
                self.assertEqual(unwrap_dialog_reply(value), value)

    def test_route_metadata_is_not_emitted(self):
        value = json.dumps({"intent": "web_search", "reply": "Текст", "query": "internal", "confidence": 0.9})
        self.assertEqual(unwrap_dialog_reply(value), "Текст")


if __name__ == "__main__":
    unittest.main()
