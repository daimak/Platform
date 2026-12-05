# -*- coding: utf-8 -*-
"""Офлайн-тесты моста (tools/llm/bridge.py): без сети, без ключей."""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("bridge", Path(__file__).with_name("bridge.py"))
bridge = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bridge)


class BridgeTests(unittest.TestCase):
    def test_strip_think_full(self):
        self.assertEqual(bridge.strip_think("<think>шум</think>Ответ"), "Ответ")

    def test_strip_think_unclosed(self):
        self.assertEqual(bridge.strip_think("<think>незакрытый"), "")

    def test_strip_think_plain(self):
        self.assertEqual(bridge.strip_think("  текст  "), "текст")
        self.assertEqual(bridge.strip_think(None), "")

    def test_mask_hides_key_tail(self):
        fake = "freellmapi-" + "abcd" + "EFgh12345"
        out = bridge.mask("ключ " + fake + " в тексте")
        self.assertIn("freellmapi-abcd…", out)
        self.assertNotIn("EFgh12345", out)

    def test_load_env_no_file_is_empty(self):
        original = bridge.load_env
        try:
            bridge.ROOT = Path("X:/__нет_такой_папки__")
            self.assertEqual(bridge.load_env(), {})
        finally:
            bridge.load_env = original

    def _temp_ledger(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ai_usage = sys.modules["ai_usage"]
        ai_usage.DATA_DIR = Path(tmp.name)
        ai_usage.LEDGER_PATH = ai_usage.DATA_DIR / "usage.json"
        return ai_usage

    def test_log_usage_records_claude_call_without_prompt(self):
        ai_usage = self._temp_ledger()
        bridge.log_usage("claude-code", "sonnet", 8470, 158, 0.0463, "Bridge claude", "ответ получен")
        record = ai_usage.dashboard_data()["requests"][0]
        self.assertEqual(record["provider_name"], "Claude Code")
        self.assertEqual(record["total_tokens"], 8628)
        self.assertEqual(record["cost_amount"], 0.0463)
        self.assertEqual(record["currency"], "USD")

    def test_log_usage_unknown_values_stay_unknown(self):
        ai_usage = self._temp_ledger()
        bridge.log_usage("freellmapi", "m", None, None, None, "Bridge free", "ответ получен")
        record = ai_usage.dashboard_data()["requests"][0]
        self.assertIsNone(record["total_tokens"])
        self.assertIsNone(record["cost_amount"])

    def test_zai_provider_is_registered(self):
        self.assertEqual(sys.modules["ai_usage"].PROVIDERS["zai-glm"]["kind"], "subscription")

    def test_log_usage_failure_does_not_break_call(self):
        self._temp_ledger()
        bridge.log_usage("no-such-provider", "m", 1, 1, None, "Bridge claude", "ok")  # ValueError глотается


if __name__ == "__main__":
    unittest.main()
