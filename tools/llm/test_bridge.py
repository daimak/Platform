# -*- coding: utf-8 -*-
"""Офлайн-тесты моста (tools/llm/bridge.py): без сети, без ключей."""
import importlib.util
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


if __name__ == "__main__":
    unittest.main()
