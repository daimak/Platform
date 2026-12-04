# -*- coding: utf-8 -*-
"""Тесты чистых функций state_probe (ничего не пишут на диск)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import state_probe as sp  # noqa: E402


class ParseDate(unittest.TestCase):
    def test_iso(self):
        self.assertEqual(sp.parse_date("Date: 2026-11-22").day, 22)

    def test_none(self):
        self.assertIsNone(sp.parse_date("нет даты"))
        self.assertIsNone(sp.parse_date(None))


class DiffCompact(unittest.TestCase):
    base = {"at": "x", "head": "a1", "stale_docs": ["A", "B"], "reports": {"holmes": "2026-11-07"}, "n": 1}

    def test_no_change(self):
        self.assertEqual(sp.diff_compact(self.base, dict(self.base, at="y")), [])

    def test_scalar_list_dict(self):
        new = {"at": "y", "head": "b2", "stale_docs": ["B", "C"], "reports": {"holmes": "2026-12-03"}, "n": 1}
        out = "|".join(sp.diff_compact(self.base, new))
        self.assertIn("head: a1 -> b2", out)
        self.assertIn("+['C'] -['A']", out)
        self.assertIn("holmes", out)


class CompactShape(unittest.TestCase):
    def test_build_compact_runs(self):
        c = sp.compact(sp.build())
        for key in ("head", "version", "stale_docs", "tasks_urgent", "services_up"):
            self.assertIn(key, c)


if __name__ == "__main__":
    unittest.main()
