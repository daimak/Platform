# -*- coding: utf-8 -*-
"""Тесты agent_tools / log_audit / path_check: чистые функции, ничего не пишут."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent_tools as at  # noqa: E402
import log_audit as la  # noqa: E402
import path_check as pc  # noqa: E402


class LogAudit(unittest.TestCase):
    def test_clean(self):
        r = la.analyze("## E-001 | 2026-10-01 | a\n## E-002 | 2026-10-02 | b\n")
        self.assertEqual((r["last"], r["duplicates"], r["gaps"]), (2, [], []))

    def test_gap_dup_corr_composite_range(self):
        t = ("## E-001 | 2026-10-01 | a\nDone E-002…E-004 в составе E-001\n## E-005 + E-006 | 2026-10-02 | b\n"
             "## E-005-CORR | 2026-10-03 | c\n## E-008 | 2026-10-04 | d\n## E-008 | 2026-10-05 | e\n")
        r = la.analyze(t)
        self.assertEqual(r["duplicates"], [8])
        self.assertEqual(r["gaps"], [7])
        self.assertEqual(r["corrections"], ["E-005-CORR"])


class PathCheck(unittest.TestCase):
    def test_extract_skips_api_and_dupes(self):
        got = pc.extract("см. `Docs/Map.md` и `/api/x/y` и снова `Docs/Map.md`, `run_agent.py`")
        self.assertEqual([p for _, p in got], ["Docs/Map.md", "run_agent.py"])


class AgentCheck(unittest.TestCase):
    def test_real_agents_pass(self):
        for p in sorted(at.AGENTS.glob("*.md")):
            self.assertEqual(at.check_file(p), [], p.name)

    def test_detects_write_tool(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "x.md"
            f.write_text("---\nname: x\ndescription: " + "a" * 50 + "\ntools: Read, Write\nmodel: sonnet\n---\nтело", encoding="utf-8")
            self.assertTrue(any("запрещённые" in m for m in at.check_file(f)))


if __name__ == "__main__":
    unittest.main()
