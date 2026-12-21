"""Offline regression tests for the model migration; no credentials or network."""
import os
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vesya_models import chat_options, model_config_summary, response_options
from vesya_tools.gpt.receipts import _extract_sync


class ModelMigrationTests(unittest.TestCase):
    def test_defaults_and_analytics_isolation(self):
        with patch.dict(os.environ, {}, clear=True):
            models = model_config_summary()
        self.assertEqual(models["dialog"], "gpt-6-luna")
        self.assertEqual(models["vision"], "gpt-6-luna")
        self.assertEqual(models["analytics"], "gpt-5.4-mini")
        self.assertEqual(models["news"], "gpt-6-luna")
        self.assertEqual(models["voice_stt"], "gpt-transcribe")
        self.assertEqual(models["file_stt"], "gpt-transcribe")

    def test_luna_api_options(self):
        self.assertEqual(response_options("gpt-6-luna"),
                         {"model": "gpt-6-luna", "reasoning": {"effort": "none"}})
        self.assertEqual(chat_options("gpt-6-luna"),
                         {"model": "gpt-6-luna", "reasoning_effort": "none"})
        self.assertEqual(response_options("gpt-5.4-mini"), {"model": "gpt-5.4-mini"})

    def test_overrides(self):
        with patch.dict(os.environ, {"V_DIALOG_MODEL": "custom", "V_ANALYTICS_MODEL": "other",
                                     "NEWS_OPENAI_MODEL": "news", "C_OPENAI_MODEL": "legacy"}, clear=True):
            models = model_config_summary()
        self.assertEqual(models["vision"], "custom")
        self.assertEqual(models["analytics"], "other")
        self.assertEqual(models["news"], "news")

    def test_receipt_uses_compatible_vision_completion_parameters(self):
        client = MagicMock()
        client.chat.completions.create.return_value = types.SimpleNamespace(
            choices=[types.SimpleNamespace(message=types.SimpleNamespace(content='{"amount_rub": 2990}'))])
        fake_sdk = types.SimpleNamespace(OpenAI=lambda: client)
        with patch.dict(sys.modules, {"openai": fake_sdk}), patch.dict(os.environ, {}, clear=True):
            result = _extract_sync(b"fake-image", "receipt.jpg", "image/jpeg")
        self.assertEqual(result["amount_rub"], 2990)
        params = client.chat.completions.create.call_args.kwargs
        self.assertEqual(params["model"], "gpt-6-luna")
        self.assertEqual(params["reasoning_effort"], "none")
        self.assertEqual(params["max_completion_tokens"], 450)
        self.assertNotIn("max_tokens", params)
        self.assertEqual(params["messages"][1]["content"][1]["type"], "image_url")


if __name__ == "__main__":
    unittest.main()
