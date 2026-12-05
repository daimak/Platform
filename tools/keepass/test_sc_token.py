"""Тесты sc_token на поддельном API (127.0.0.1) и тестовой базе KeePassXC.

Запуск из папки tools/keepass:  python -m unittest test_sc_token
Требуется установленный keepassxc-cli (иначе тесты пропускаются). Значения — фикстуры.
"""
import contextlib
import io
import json
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

import sc_token
from kpcli import DEFAULT_CLI

MASTER = "test"  # мастер-пароль тестовой базы
FIXTURES = ["FIXTOKEN123", "panel-pass-42", "panel-pass-new"]
STATE = {}

STUB_STORE = '''
import os, tempfile
from pathlib import Path
class TokenStoreError(Exception): pass
TOKEN_PATH = Path(__file__).resolve().parent / ".local" / "token.fixture"
def valid_token(token): return isinstance(token, str) and 0 < len(token) <= 16384 and not any(c.isspace() for c in token)
def exists(): return TOKEN_PATH.is_file()
def save(token):
    if not valid_token(token): raise TokenStoreError("bad token")
    TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=TOKEN_PATH.parent, delete=False) as f:
        name = f.name; f.write(token.encode("utf-8"))
    os.replace(name, TOKEN_PATH)
def load():
    if not exists(): raise TokenStoreError("нет файла")
    token = TOKEN_PATH.read_text(encoding="utf-8")
    if not valid_token(token): raise TokenStoreError("повреждён")
    return token
def delete():
    try: TOKEN_PATH.unlink()
    except FileNotFoundError: pass
'''


class FakeApi(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, code, body=None, headers=None):
        data = json.dumps(body).encode("utf-8") if body is not None else b""
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path != "/identity/v3/auth/tokens":
            return self._send(404, {})
        user = json.loads(raw)["auth"]["identity"]["password"]["user"]
        if user["password"] != STATE["password"]:
            return self._send(401, {"error": "bad credentials"})
        STATE["seen_user"] = {k: user[k] for k in ("name", "domain")}
        self._send(STATE.get("auth", 201), {"token": {"expires_at": "2030-01-02T03:04:05Z"}},
                   {"X-Subject-Token": STATE["token"]})

    def do_GET(self):
        if STATE.get("reject") or self.headers.get("X-Auth-Token") != STATE["token"]:
            return self._send(401, {})
        self._send(200, {"networks": [{"name": name} for name in STATE["networks"]]})


class TokenTests(unittest.TestCase):
    def setUp(self):
        if not Path(DEFAULT_CLI).is_file():
            self.skipTest("нет keepassxc-cli")
        STATE.clear()
        STATE.update(password="panel-pass-42", token="FIXTOKEN123",
                     networks=["external-network", "fix-project-net"], auth=201)
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "store").mkdir()
        (root / "store" / "token_store.py").write_text(STUB_STORE, encoding="utf-8")
        self.server = HTTPServer(("127.0.0.1", 0), FakeApi)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        port = self.server.server_address[1]
        self.cfg = root / "cfg.json"
        self.cfg.write_text(json.dumps({
            "auth_url": f"http://127.0.0.1:{port}/identity/v3/auth/tokens",
            "api_url": f"http://127.0.0.1:{port}",
            "exclude_network": "external-network",
            "store_dir": str(root / "store"),
            "env_name": "FIX_TEST_ENV",
        }), encoding="utf-8")
        self.db = root / "t.kdbx"
        subprocess.run([DEFAULT_CLI, "db-create", "-p", "-q", str(self.db)],
                       input=f"{MASTER}\n{MASTER}\n".encode("utf-8"), capture_output=True, check=True)
        self.store_file = root / "store" / ".local" / "token.fixture"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def run_tool(self, args=(), secrets=(), boxes=(), answers=()):
        """Возвращает (код, весь вывод). secrets — мастер-пароль, boxes — ввод в окошке пароля, answers — обычный."""
        out = io.StringIO()
        pending_secrets, pending_boxes, pending_answers = list(secrets), list(boxes), list(answers)
        with mock.patch.object(sc_token.getpass, "getpass", side_effect=lambda *a, **k: pending_secrets.pop(0)), \
                mock.patch.object(sc_token, "ask_secret_box", side_effect=lambda *a, **k: pending_boxes.pop(0)), \
                mock.patch("builtins.input", side_effect=lambda *a, **k: pending_answers.pop(0)), \
                contextlib.redirect_stdout(out):
            code = sc_token.main(["--config", str(self.cfg), "--db", str(self.db), "--no-env", *args])
        return code, out.getvalue()

    def assertNoLeak(self, text):
        for value in FIXTURES + [MASTER]:
            self.assertNotIn(value, text)

    def test_first_run_asks_creds_once_and_saves_token(self):
        code, text = self.run_tool(secrets=[MASTER], boxes=["panel-pass-42"], answers=["fixuser", "42", "fix-project"])
        self.assertEqual(code, 0, text)
        self.assertEqual(self.store_file.read_text(encoding="utf-8"), "FIXTOKEN123")
        self.assertEqual(STATE["seen_user"], {"name": "fixuser", "domain": {"name": "42"}})
        for fragment in ("Доступ к панели сохранён", "записан в хранилище", "действует до 2030-01-02"):
            self.assertIn(fragment, text)
        self.assertNoLeak(text)
        listing = subprocess.run([DEFAULT_CLI, "ls", "-q", "-R", str(self.db)], input=f"{MASTER}\n".encode(),
                                 capture_output=True).stdout.decode("utf-8")
        for title in sc_token.ENTRIES.values():
            self.assertIn(title, listing)
        self.assertNotIn("FIXTOKEN123", listing)

    def test_second_run_needs_only_master_password(self):
        self.run_tool(secrets=[MASTER], boxes=["panel-pass-42"], answers=["fixuser", "42", "fix-project"])
        before = self.store_file.stat().st_mtime_ns
        code, text = self.run_tool(secrets=[MASTER])
        self.assertEqual(code, 0, text)
        self.assertNotIn("Логин панели", text)
        self.assertNoLeak(text)
        self.assertGreaterEqual(self.store_file.stat().st_mtime_ns, before)

    def test_wrong_panel_password_saves_nothing(self):
        STATE["password"] = "other"
        code, text = self.run_tool(secrets=[MASTER], boxes=["panel-pass-42"], answers=["fixuser", "42", "fix-project"])
        self.assertEqual(code, 1)
        self.assertIn("неверны", text)
        self.assertIn("Сводка без значений", text)
        self.assertIn("не-латинских среди них: 0", text)
        self.assertFalse(self.store_file.exists())
        self.assertNoLeak(text)

    def test_pasted_password_with_stray_space_is_trimmed_and_resaved(self):
        code, text = self.run_tool(secrets=[MASTER], boxes=["panel-pass-42 \r\n"], answers=["fixuser", "42", "fix-project"])
        self.assertEqual(code, 0, text)
        self.assertEqual(self.store_file.read_text(encoding="utf-8"), "FIXTOKEN123")
        self.assertIn("лишние пробелы", text)  # при вводе
        self.assertNoLeak(text)
        # второй запуск берёт из базы уже вычищенный пароль и проходит без окошка
        code, text = self.run_tool(secrets=[MASTER])
        self.assertEqual(code, 0, text)
        self.assertNotIn("лишние пробелы", text)

    def test_token_of_wrong_project_is_not_saved(self):
        STATE["networks"] = ["external-network"]
        code, text = self.run_tool(secrets=[MASTER], boxes=["panel-pass-42"], answers=["fixuser", "42", "fix-project"])
        self.assertEqual(code, 1)
        self.assertIn("только внешнюю сеть", text)
        self.assertFalse(self.store_file.exists())
        self.assertNoLeak(text)

    def test_token_rejected_by_api_is_not_saved(self):
        STATE["reject"] = True
        code, text = self.run_tool(secrets=[MASTER], boxes=["panel-pass-42"], answers=["fixuser", "42", "fix-project"])
        self.assertEqual(code, 1)
        self.assertIn("API не принимает", text)
        self.assertFalse(self.store_file.exists())
        self.assertNoLeak(text)

    def test_api_down_is_reported_without_traceback(self):
        self.server.shutdown()
        code, text = self.run_tool(secrets=[MASTER], boxes=["panel-pass-42"], answers=["fixuser", "42", "fix-project"])
        self.assertEqual(code, 1)
        self.assertIn("Нет связи с API", text)
        self.assertNotIn("Traceback", text)
        self.assertNoLeak(text)

    def test_status_valid_expired_and_unreachable(self):
        self.run_tool(secrets=[MASTER], boxes=["panel-pass-42"], answers=["fixuser", "42", "fix-project"])
        code, text = self.run_tool(["--status"])
        self.assertEqual(code, 0, text)
        self.assertIn("действует", text)
        self.assertNotIn("истёк", text)
        STATE["reject"] = True
        code, text = self.run_tool(["--status"])
        self.assertEqual(code, 1)
        self.assertIn("истёк или отозван", text)
        self.server.shutdown()
        code, text = self.run_tool(["--status"])
        self.assertEqual(code, 1)
        self.assertIn("не проверен", text)
        self.assertNoLeak(text)

    def test_reset_creds_replaces_panel_password(self):
        self.run_tool(secrets=[MASTER], boxes=["panel-pass-42"], answers=["fixuser", "42", "fix-project"])
        STATE["password"] = "panel-pass-new"
        code, text = self.run_tool(["--reset-creds"], secrets=[MASTER], boxes=["panel-pass-new"],
                                   answers=["fixuser", "42", "fix-project"])
        self.assertEqual(code, 0, text)
        self.assertNoLeak(text)
        code, text = self.run_tool(secrets=[MASTER])  # дальше снова только мастер-пароль
        self.assertEqual(code, 0, text)

    def test_setup_does_files_and_token_with_one_password(self):
        import import_files
        import setup
        home = Path(self.tmp.name) / "home"
        (home / ".ssh").mkdir(parents=True)
        (home / ".ssh" / "k1").write_bytes(b"FIXKEY-BODY")
        (home / ".ssh" / "k1.pub").write_text("pub")
        with mock.patch.object(import_files, "HOME", home), mock.patch.object(import_files, "FILES", []), \
                mock.patch.object(import_files, "LOCAL_PLAN", Path(self.tmp.name) / "none.json"), \
                mock.patch("builtins.input", side_effect=["fixuser", "42", "fix-project"]), \
                mock.patch.object(sc_token.getpass, "getpass", return_value="panel-pass-42"):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                setup.run(self.db, MASTER, str(self.cfg), plan=Path(self.tmp.name) / "none.json", tell=out.write)
        text = out.getvalue()
        self.assertIn("Шаг 1 из 2", text)
        self.assertIn("SSH ключи/k1:", text)
        self.assertIn("Шаг 2 из 2", text)
        self.assertEqual(self.store_file.read_text(encoding="utf-8"), "FIXTOKEN123")
        self.assertNoLeak(text)

    def test_missing_config_and_store_are_explained(self):
        code, text = self.run_tool(["--config", str(Path(self.tmp.name) / "nope.json")], secrets=[MASTER])
        self.assertEqual(code, 1)
        self.assertIn("Нет файла настроек", text)
        cfg = json.loads(self.cfg.read_text(encoding="utf-8"))
        cfg["store_dir"] = str(Path(self.tmp.name) / "nowhere")
        self.cfg.write_text(json.dumps(cfg), encoding="utf-8")
        code, text = self.run_tool(secrets=[MASTER])
        self.assertEqual(code, 1)
        self.assertIn("token_store.py", text)

    def test_wrong_master_password_stops_before_anything(self):
        code, text = self.run_tool(secrets=["wrong-master"], answers=["fixuser", "42", "fix-project"])
        self.assertEqual(code, 1)
        self.assertIn("База не открылась", text)
        self.assertNotIn("seen_user", STATE)
        self.assertFalse(self.store_file.exists())


if __name__ == "__main__":
    unittest.main()
