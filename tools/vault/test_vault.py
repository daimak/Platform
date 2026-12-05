# -*- coding: utf-8 -*-
"""Офлайн-тесты хранилища (tools/vault/vault.py): временный каталог, фиктивные значения, без сети.

Инструмент вызывается как процесс — проверяются настоящие stdout, stderr, файлы манифеста и журнала.
Нужен gpg в PATH; без него тесты пропускаются. Ничего в профиле пользователя не создаётся:
HOME/USERPROFILE/APPDATA/LOCALAPPDATA подменяются пустым каталогом, который проверяется в конце.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

VAULT = Path(__file__).with_name("vault.py")
PASS = "fixture-passphrase-for-unit-tests-only"
SECRETS = {
    "FIXTURE_ONE_KEY": "fixture-value-one-Qw7zLp0a",
    "FIXTURE_TWO_TOKEN": "fixture-value-two-Xy93KmBz",
    "FIXTURE_THIRD_SECRET": "fixture-value-three-Hello#World'(q)\"x",
}
QUOTED = "fixture-ends-with-a-quote\""
COLD_ID = "fixture.archive"
COLD_BYTES = os.urandom(4096)


def parse_env(text):
    rows = {}
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            name, value = line.split("=", 1)
            rows[name.strip()] = value.strip().strip('"').strip("'")
    return rows


@unittest.skipUnless(shutil.which("gpg"), "нет gpg в PATH")
class VaultTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="vault-test-"))
        self.home = self.tmp / "home"          # подменный профиль: должен остаться пустым
        self.home.mkdir()
        self.root = self.tmp / "vault"
        self.pf = self.tmp / "pass.txt"
        self.pf.write_text(PASS + "\n", encoding="utf-8")
        env = dict(os.environ)
        for key in ("VAULT_ROOT", "VAULT_PASSPHRASE_FILE", "VAULT_GPG"):
            env.pop(key, None)
        for key in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA"):
            env[key] = str(self.home)
        self.env = env

    def tearDown(self):
        self.assertEqual(sorted(os.listdir(self.home)), [], "в подменном профиле что-то создано")
        shutil.rmtree(self.tmp, ignore_errors=True)

    # --- помощники ---
    def vault(self, *args, root=None, tool=None, pf=None):  # не «run»: это имя занято unittest
        cmd = [sys.executable, "-I", str(tool or VAULT)]
        if root is not None:
            cmd += ["--root", str(root)]
        cmd += [args[0]]
        if pf is not None:
            # сразу за командой: пароль — её параметр, а у `run` всё после `--` уходит дочернему процессу
            cmd += ["--passphrase-file", str(pf)]
        cmd += list(args[1:])
        r = subprocess.run(cmd, capture_output=True, env=self.env, timeout=600)
        out = r.stdout.decode("utf-8", "replace")
        err = r.stderr.decode("utf-8", "replace")
        self.assertEqual(list((self.root / ".tmp").glob("*")) if (self.root / ".tmp").exists() else [],
                         [], "в .tmp остался открытый текст")
        return r.returncode, out, err

    def assert_no_leak(self, *texts):
        for text in texts:
            self.assertNotIn(PASS, text)
            for value in SECRETS.values():
                self.assertNotIn(value, text)

    def assert_files_clean(self, base):
        """Открытый текст — только в hot/.env; passphrase — нигде; значения — не в контейнерах."""
        for path in sorted(base.rglob("*")):
            if not path.is_file():
                continue
            data = path.read_bytes()
            self.assertNotIn(PASS.encode("utf-8"), data, "passphrase в файле %s" % path.name)
            if path.name == ".env":
                continue
            for value in SECRETS.values():
                self.assertNotIn(value.encode("utf-8"), data, "значение в файле %s" % path.name)
            self.assertNotIn(COLD_BYTES, data, "холодный файл открытым: %s" % path.name)

    def build(self, root=None):
        """init + импорт трёх горячих и одного холодного + render. Возвращает (root, hot/.env как словарь)."""
        root = Path(root) if root else self.root
        src = self.tmp / ("source-%d.env" % len(list(self.tmp.iterdir())))
        src.write_text("# фиктивный файл\nFIXTURE_ONE_KEY=%s\nFIXTURE_TWO_TOKEN=\"%s\"\n"
                       "export FIXTURE_THIRD_SECRET='%s'\n" % (
                           SECRETS["FIXTURE_ONE_KEY"], SECRETS["FIXTURE_TWO_TOKEN"],
                           SECRETS["FIXTURE_THIRD_SECRET"]), encoding="utf-8")
        cold = src.with_suffix(".bin")
        cold.write_bytes(COLD_BYTES)
        rc, out, err = self.vault("init", root=root)
        self.assertEqual(rc, 0, err)
        rc, out, err = self.vault("import", "--from", str(src), root=root, pf=self.pf)
        self.assertEqual(rc, 0, err)
        self.assert_no_leak(out, err)
        rc, out, err = self.vault("import", "--cold", "--id", COLD_ID, "--class", "K4", "--from", str(cold),
                                root=root, pf=self.pf)
        self.assertEqual(rc, 0, err)
        self.assert_no_leak(out, err)
        rc, out, err = self.vault("render", root=root, pf=self.pf)
        self.assertEqual(rc, 0, err)
        hot = (root / "hot" / ".env").read_text(encoding="utf-8")
        self.assertEqual(parse_env(hot), SECRETS)
        return root, hot

    # --- тесты ---
    def test_no_root_creates_nothing(self):
        env = dict(self.env)
        for args in (["init"], ["manifest"], ["verify"]):
            r = subprocess.run([sys.executable, "-I", str(VAULT)] + args, capture_output=True, env=env, timeout=120)
            self.assertEqual(r.returncode, 2)
            self.assertIn("--root", r.stderr.decode("utf-8", "replace"))
        self.assertFalse(self.root.exists())
        self.assertEqual(sorted(os.listdir(self.tmp)), ["home", "pass.txt"])

    def test_init_refuses_inside_git_repo(self):
        repo = self.tmp / "repo"
        (repo / ".git").mkdir(parents=True)
        rc, out, err = self.vault("init", root=repo / "vault")
        self.assertEqual(rc, 1)
        self.assertIn("git", err)
        self.assertFalse((repo / "vault").exists())

    def test_full_cycle_and_restore_on_clean_place(self):
        root, hot = self.build()
        rc, out, err = self.vault("verify", root=root, pf=self.pf)
        self.assertEqual(rc, 0, err)
        self.assertIn("проблем 0", out)
        self.assert_no_leak(out, err)
        rc, out, err = self.vault("manifest", root=root)
        self.assertEqual(rc, 0, err)
        for name in list(SECRETS) + [COLD_ID]:
            self.assertIn(name, out)
        self.assert_no_leak(out, err)

        # выгрузка на «носитель»
        bundle = self.tmp / "носитель-1" / "bundle"
        rc, out, err = self.vault("export", "--to", str(bundle), root=root)
        self.assertEqual(rc, 0, err)
        self.assertEqual(sorted(p.name for p in bundle.iterdir()),
                         ["cold", "journal.jsonl", "kit", "manifest.json"])
        self.assertTrue((bundle / "kit" / "vault.py").exists())
        self.assertTrue((bundle / "kit" / "RESTORE.md").exists())
        self.assert_no_leak(out, err)
        self.assert_files_clean(bundle)

        # «машина умерла»: чистое место, инструмент — копия из kit/, путь с кириллицей и пробелом
        fresh = self.tmp / "новая машина" / "хранилище"
        rc, out, err = self.vault("restore", "--from", str(bundle), root=fresh, tool=bundle / "kit" / "vault.py",
                                pf=self.pf)
        self.assertEqual(rc, 0, err)
        self.assertIn("restore: записей 4, проблем 0", out)
        self.assert_no_leak(out, err)
        rc, out, err = self.vault("render", root=fresh, tool=bundle / "kit" / "vault.py", pf=self.pf)
        self.assertEqual(rc, 0, err)
        self.assertEqual(parse_env((fresh / "hot" / ".env").read_text(encoding="utf-8")), SECRETS)
        self.assertEqual(parse_env(hot), parse_env((fresh / "hot" / ".env").read_text(encoding="utf-8")))
        rc, out, err = self.vault("verify", root=fresh, pf=self.pf)
        self.assertEqual(rc, 0, err)
        self.assertIn("проблем 0", out)
        self.assertFalse((fresh / ".env").exists())
        # манифест и журналы совпадают по составу, в журнале есть restore
        self.assertEqual(json.loads((fresh / "manifest.json").read_text(encoding="utf-8"))["secrets"],
                         json.loads((root / "manifest.json").read_text(encoding="utf-8"))["secrets"])
        actions = [json.loads(line)["action"] for line in (fresh / "journal.jsonl").read_text(
            encoding="utf-8").splitlines()]
        self.assertEqual(actions[-1], "verify")
        self.assertEqual(actions[-3:-1], ["restore", "render"])
        # копия несёт журнал с историей — записи init в нём и быть должно
        rc, out, err = self.vault("journal", root=fresh)
        self.assert_no_leak(out, err)
        for base in (root, fresh, self.tmp / "носитель-1"):
            self.assert_files_clean(base)

    def test_wrong_passphrase_fails_without_output(self):
        root, _ = self.build()
        wrong = self.tmp / "wrong.txt"
        wrong.write_text("not-the-fixture-passphrase", encoding="utf-8")
        rc, out, err = self.vault("verify", root=root, pf=wrong)
        self.assertEqual(rc, 1)
        self.assertIn("не открылся", out)
        self.assertNotIn("fixture-value", out + err)
        self.assertNotIn("not-the-fixture", out + err)
        (root / "hot" / ".env").unlink()
        rc, out, err = self.vault("render", root=root, pf=wrong)
        self.assertEqual(rc, 1)
        self.assertIn("ОШИБКА", err)
        self.assertFalse((root / "hot" / ".env").exists())

    def test_tampered_container_is_detected(self):
        root, _ = self.build()
        path = root / "cold" / "FIXTURE_ONE_KEY.gpg"
        raw = bytearray(path.read_bytes())
        raw[len(raw) - 3] ^= 0xFF
        path.write_bytes(bytes(raw))
        rc, out, err = self.vault("verify", root=root, pf=self.pf)
        self.assertEqual(rc, 1)
        self.assertIn("ПРОБЛЕМА", out)
        self.assertIn("проблем 1", out)
        self.assert_no_leak(out, err)
        path.unlink()
        rc, out, err = self.vault("verify", root=root, pf=self.pf)
        self.assertEqual(rc, 1)
        self.assertIn("отсутствует", out)

    def test_rotate_bumps_version_and_renders_new_value(self):
        root, _ = self.build()
        new_value = "fixture-rotated-value-Zz44Pn"
        src = self.tmp / "new.txt"
        src.write_text(new_value + "\n", encoding="utf-8")
        rc, out, err = self.vault("rotate", "FIXTURE_ONE_KEY", "--from", str(src), root=root, pf=self.pf)
        self.assertEqual(rc, 0, err)
        self.assertIn("rotate FIXTURE_ONE_KEY: ок (v2)", out)
        self.assertNotIn(new_value, out + err)
        rc, out, err = self.vault("verify", root=root, pf=self.pf)
        self.assertEqual(rc, 1)  # hot/.env ещё старое
        rc, out, err = self.vault("render", root=root, pf=self.pf)
        self.assertEqual(rc, 0, err)
        hot = parse_env((root / "hot" / ".env").read_text(encoding="utf-8"))
        self.assertEqual(hot["FIXTURE_ONE_KEY"], new_value)
        self.assertEqual(hot["FIXTURE_TWO_TOKEN"], SECRETS["FIXTURE_TWO_TOKEN"])
        rc, out, err = self.vault("verify", root=root, pf=self.pf)
        self.assertEqual(rc, 0, err)
        rc, out, err = self.vault("manifest", root=root)
        self.assertIn("v2", out)
        for line in (root / "journal.jsonl").read_text(encoding="utf-8").splitlines():
            self.assertNotIn(new_value, line)
            self.assertNotIn(PASS, line)

    def test_run_puts_secret_in_child_env_only(self):
        root, _ = self.build()
        code = "import os, sys; sys.stdout.write(os.environ['FIXTURE_CHILD_VAR'])"
        rc, out, err = self.vault("run", "--secret", "FIXTURE_TWO_TOKEN", "--env", "FIXTURE_CHILD_VAR", "--",
                                sys.executable, "-I", "-c", code, root=root, pf=self.pf)
        self.assertEqual(rc, 0, err)
        self.assertEqual(out, SECRETS["FIXTURE_TWO_TOKEN"])  # это напечатал сам ребёнок
        self.assertEqual(err, "")
        self.assertNotIn(PASS, out)
        rc, out, err = self.vault("run", "--secret", COLD_ID, "--env", "FIXTURE_CHILD_VAR", "--",
                                sys.executable, "-I", "-c", "pass", root=root, pf=self.pf)
        self.assertEqual(rc, 1)
        self.assertIn("run работает только", err)
        for line in (root / "journal.jsonl").read_text(encoding="utf-8").splitlines():
            self.assertNotIn(SECRETS["FIXTURE_TWO_TOKEN"], line)

    def test_import_conflict_needs_replace(self):
        root, _ = self.build()
        src = self.tmp / "again.env"
        src.write_text("FIXTURE_ONE_KEY=fixture-changed-value-Hh55Qq\nFIXTURE_NEW_NAME=fixture-added-value-Jj66Rr\n",
                       encoding="utf-8")
        rc, out, err = self.vault("import", "--from", str(src), root=root, pf=self.pf)
        self.assertEqual(rc, 1)
        self.assertIn("уже есть", err)
        self.assertNotIn("FIXTURE_NEW_NAME", (root / "manifest.json").read_text(encoding="utf-8"))
        rc, out, err = self.vault("import", "--from", str(src), "--replace", root=root, pf=self.pf)
        self.assertEqual(rc, 0, err)
        self.assertIn("replace FIXTURE_ONE_KEY: ок (v2)", out)
        self.assertIn("import FIXTURE_NEW_NAME: ок (v1)", out)
        self.assert_no_leak(out, err)
        for word in ("fixture-changed-value-Hh55Qq", "fixture-added-value-Jj66Rr"):
            self.assertNotIn(word, out + err)
            self.assertNotIn(word, (root / "journal.jsonl").read_text(encoding="utf-8"))

    def test_value_with_edge_quote_is_refused(self):
        """Читатели .env снимают кавычки с концов: значение, кончающееся кавычкой, исказится."""
        root, _ = self.build()
        src = self.tmp / "quoted.env"
        src.write_text("FIXTURE_Q='%s'\nFIXTURE_NEW_NAME=fixture-ok-value\n" % QUOTED, encoding="utf-8")
        rc, out, err = self.vault("import", "--from", str(src), root=root, pf=self.pf)
        self.assertEqual(rc, 1)
        self.assertIn("FIXTURE_Q: значение начинается или заканчивается кавычкой", err)
        self.assertNotIn("FIXTURE_NEW_NAME", (root / "manifest.json").read_text(encoding="utf-8"))
        src.write_text("FIXTURE_NEW_NAME=fixture-ok-value\n", encoding="utf-8")
        rc, out, err = self.vault("import", "--from", str(src), root=root, pf=self.pf)
        self.assertEqual(rc, 0, err)
        quoted = self.tmp / "q.txt"
        quoted.write_text(QUOTED, encoding="utf-8")
        rc, out, err = self.vault("rotate", "FIXTURE_NEW_NAME", "--from", str(quoted), root=root, pf=self.pf)
        self.assertEqual(rc, 1)
        self.assertIn("кавычкой", err)

    def test_passphrase_file_inside_vault_is_refused(self):
        root, _ = self.build()
        inside = root / "pass.txt"
        inside.write_text(PASS, encoding="utf-8")
        rc, out, err = self.vault("verify", root=root, pf=inside)
        self.assertEqual(rc, 1)
        self.assertIn("внутри хранилища", err)
        inside.unlink()

    def test_passphrase_via_environment_variable(self):
        root, _ = self.build()
        self.env["VAULT_PASSPHRASE_FILE"] = str(self.pf)
        rc, out, err = self.vault("verify", root=root)
        self.assertEqual(rc, 0, err)
        self.assertNotIn(PASS, out)


if __name__ == "__main__":
    unittest.main()
