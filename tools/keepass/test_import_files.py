"""Тесты import_files на тестовой базе KeePassXC и поддельных файлах.

Запуск из папки tools/keepass:  python -m unittest test_import_files
"""
import contextlib
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import import_files
from kpcli import DEFAULT_CLI

MASTER = "test"
KEY_BODY = b"-----BEGIN OPENSSH PRIVATE KEY-----\nFIXTURE-KEY-BODY-0001\n-----END OPENSSH PRIVATE KEY-----\n"
SECRET = "FIX-CODE-SECRET-7788"


class ImportFilesTests(unittest.TestCase):
    def setUp(self):
        if not Path(DEFAULT_CLI).is_file():
            self.skipTest("нет keepassxc-cli")
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        home = root / "home"
        (home / ".ssh").mkdir(parents=True)
        (home / ".ssh" / "id_ed25519").write_bytes(KEY_BODY)
        (home / ".ssh" / "id_ed25519.pub").write_text("ssh-ed25519 FIXPUB", encoding="utf-8")
        (home / ".kube").mkdir()
        (home / ".kube" / "config").write_text("apiVersion: v1\nclusters: []\n", encoding="utf-8")
        self.source = root / "code.py"
        self.source.write_text('import os\nKEY = "placeholder"\n' + f'KEY = "{SECRET}"\n', encoding="utf-8")
        self.db = root / "t.kdbx"
        subprocess.run([DEFAULT_CLI, "db-create", "-p", "-q", str(self.db)],
                       input=f"{MASTER}\n{MASTER}\n".encode(), capture_output=True, check=True)
        self.plan = root / "plan.json"
        self.plan.write_text(json.dumps([
            {"entry": "SSH ключи/копия", "path": str(home / ".ssh" / "id_ed25519"),
             "same_as": str(home / ".ssh" / "id_ed25519")},
            {"entry": "Без пути", "entry_note": "broken"},
        ]), encoding="utf-8")
        files = [("Файлы доступа/Docker config.json", home / ".docker" / "config.json", "файла нет"),
                 ("Файлы доступа/kube config", home / ".kube" / "config", "файл целиком")]
        values = [("Ключи в коде/KEY", self.source, "KEY", "из кода"),
                  ("Ключи в коде/NOPE", self.source, "NOPE", "нет такой")]
        self.patches = [mock.patch.object(import_files, "HOME", home),
                        mock.patch.object(import_files, "FILES", files),
                        mock.patch.object(import_files, "VALUES", values),
                        mock.patch.object(import_files, "LOCAL_PLAN", self.plan)]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in self.patches:
            patch.stop()
        self.tmp.cleanup()

    def run_tool(self, password=MASTER):
        out = io.StringIO()
        with mock.patch.object(import_files.getpass, "getpass", return_value=password), \
                contextlib.redirect_stdout(out):
            code = import_files.main(["--db", str(self.db), "--plan", str(self.plan)])
        return code, out.getvalue()

    def entries(self):
        listing = subprocess.run([DEFAULT_CLI, "ls", "-q", "-R", str(self.db)], input=f"{MASTER}\n".encode(),
                                 capture_output=True).stdout.decode("utf-8")
        return [line.strip() for line in listing.splitlines() if line.strip()]

    def test_files_values_and_local_plan(self):
        code, text = self.run_tool()
        self.assertEqual(code, 0, text)
        self.assertIn("SSH ключи/id_ed25519: 92 байт, записано, сверка ок", text)
        self.assertIn("Файлы доступа/Docker config.json: нет файла — пропуск", text)
        self.assertIn("Ключи в коде/KEY: записано, сверка ок (строка 3)", text)  # берётся последнее присваивание
        self.assertIn("Ключи в коде/NOPE: NOPE в исходнике не найдена — пропуск", text)
        self.assertIn("совпадает с id_ed25519", text)
        self.assertIn("пропущено: 3", text)
        self.assertNotIn("FIXTURE-KEY-BODY", text)
        self.assertNotIn(SECRET, text)
        self.assertNotIn(MASTER, text)
        self.assertEqual(self.entries(), ["SSH ключи/", "id_ed25519", "Файлы доступа/", "kube config",
                                          "Ключи в коде/", "KEY"])
        # исходник не тронут
        self.assertEqual(self.source.read_text(encoding="utf-8").splitlines()[1], 'KEY = "placeholder"')

    def test_last_literal_wins(self):
        # finditer: заглушка на строке 2, настоящее — на строке 3; берётся последнее
        value, line = import_files.find_literal(self.source, "KEY")
        self.assertEqual((value, line), (SECRET, 3))
        self.assertEqual(import_files.find_literal(self.source, "NOPE"), (None, None))

    def test_rerun_replaces_attachment_and_value(self):
        self.run_tool()
        home = Path(self.tmp.name) / "home"
        (home / ".ssh" / "id_ed25519").write_bytes(b"SECOND-BODY-2222")
        self.source.write_text('KEY = "SECOND-VALUE-3333"\n', encoding="utf-8")
        code, text = self.run_tool()
        self.assertEqual(code, 0, text)
        base = import_files.Base(self.db, MASTER)
        self.assertEqual(base.get("SSH ключи/id_ed25519"), "")  # вложение в поле Password не попадает
        self.assertEqual(base.get("Ключи в коде/KEY"), "SECOND-VALUE-3333")
        self.assertIn("строка 1", base.get("Ключи в коде/KEY", "Notes"))

    def test_wrong_master_password(self):
        code, text = self.run_tool(password="wrong")
        self.assertEqual(code, 1)
        self.assertIn("База не открылась", text)


if __name__ == "__main__":
    unittest.main()
