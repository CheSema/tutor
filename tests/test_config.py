import os
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from vocab_tutor.config import AISettings, TelegramSettings


class SettingsTests(TestCase):
    @patch.dict(os.environ, {}, clear=True)
    def test_local_mode_needs_no_credentials(self):
        self.assertIsNone(AISettings.load(Path("local.sqlite3")))
        with self.assertRaises(ValueError):
            TelegramSettings.load()
        with self.assertRaises(ValueError):
            AISettings.load(Path("local.sqlite3"), required=True)

    @patch.dict(os.environ, {
        "TELEGRAM_BOT_TOKEN": "fixture-only",
        "PILOT_TELEGRAM_USER_ID": "42",
        "PILOT_AI_PROVIDER": "openrouter",
        "PILOT_OPENAI_API_KEY": "sk-or-fixture-only",
    }, clear=True)
    def test_legacy_environment_and_redaction(self):
        telegram = TelegramSettings.load()
        ai = AISettings.load(Path("data/owner.sqlite3"))
        self.assertEqual(telegram.owner, 42)
        self.assertEqual(ai.usage_path, Path("data/ai-usage.sqlite3"))
        self.assertEqual(ai.model, "openai/gpt-4.1-mini")
        self.assertNotIn("fixture-only", repr((ai, telegram)))
        os.environ["PILOT_AI_PROVIDER"] = "openai"
        with self.assertRaises(ValueError):
            AISettings.load(Path("data/owner.sqlite3"))
