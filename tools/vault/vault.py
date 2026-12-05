#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Хранилище секретов Платформы — прототип этапа 0 (gpg-симметричные контейнеры, stdlib-only).

  python -I tools/vault/vault.py --root КАТ init                                 # создать пустое хранилище
  python -I tools/vault/vault.py --root КАТ import --from ФАЙЛ.env                # горячие: NAME=VALUE
  python -I tools/vault/vault.py --root КАТ import --cold --id РОЛЬ --from ФАЙЛ   # холодные: файл целиком
  python -I tools/vault/vault.py --root КАТ manifest                              # перечень (только имена)
  python -I tools/vault/vault.py --root КАТ journal                               # журнал (только метаданные)
  python -I tools/vault/vault.py --root КАТ render                                # горячие → hot/.env
  python -I tools/vault/vault.py --root КАТ verify                                # контейнеры и hot/.env
  python -I tools/vault/vault.py --root КАТ export --to КАТАЛОГ                   # зашифрованный набор для носителя
  python -I tools/vault/vault.py --root НОВЫЙ restore --from КАТАЛОГ              # восстановление «на чистом месте»
  python -I tools/vault/vault.py --root КАТ rotate ИМЯ --from ФАЙЛ                # новое значение, версия +1
  python -I tools/vault/vault.py --root КАТ run --secret ИМЯ --env ИМЯ -- КОМАНДА

Корень — обязательный --root (или VAULT_ROOT); по умолчанию ничего нигде не создаётся.
Passphrase — файл (--passphrase-file или VAULT_PASSPHRASE_FILE) либо ввод с клавиатуры; в аргументах
командной строки её нет. gpg вызывается с --passphrase-fd 0 и своим --homedir внутри корня (профиль
пользователя не трогается), после каждой операции gpg-agent убивается.

Значения попадают только в hot/.env (render) и в окружение команды (run). Манифест, журнал и stdout
содержат одни имена; перед записью манифеста и журнала стоит проверка на случайное значение.
Ограничение прототипа: при шифровании открытое значение на секунду лежит файлом в <корень>/.tmp/
(passphrase уже занимает дескриптор 0, а передать дескриптор 3 из-под Windows Python нельзя);
файл затирается и удаляется. При расшифровке открытого текста на диске нет.
"""

import argparse
import getpass
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

MANIFEST = "manifest.json"
JOURNAL = "journal.jsonl"
ENV_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
CLASSES = ("K1", "K2", "K3", "K4")
GPG_TIMEOUT = 300


class VaultError(Exception):
    """Ошибка инструмента. Текст безопасен для печати: без значений и без stderr gpg."""


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def to_posix(path) -> str:
    """C:\\a\\b → /c/a/b (вид пути для MSYS-сборки gpg из Git for Windows)."""
    m = re.match(r"^([A-Za-z]):[\\/](.*)$", os.path.abspath(str(path)))
    if not m:
        return str(path).replace("\\", "/")
    return "/" + m.group(1).lower() + "/" + m.group(2).replace("\\", "/")


def parse_env(text: str) -> list:
    """Текст .env → [(имя, значение)] по порядку; кавычки снимаются, комментарии пропускаются."""
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.removeprefix("export ").split("=", 1)
        pair = (name.strip(), value.strip().strip('"').strip("'"))
        if ENV_NAME_RE.match(pair[0]):
            rows.append(pair)
    return rows


def write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".new-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def wipe(path: str) -> None:
    """Best-effort: затереть случайными байтами и удалить (гарантии для SSD нет)."""
    try:
        size = os.path.getsize(path)
        with open(path, "rb+") as f:
            f.write(os.urandom(size))
            f.flush()
            os.fsync(f.fileno())
    except OSError:
        pass
    try:
        os.unlink(path)
    except OSError:
        pass


class Guard:
    """Не даёт значению попасть в манифест, журнал и stdout (если вместо имени подставили значение)."""

    def __init__(self):
        self.values = []

    def add(self, value: bytes) -> None:
        if len(value) >= 6:
            self.values.append(value)

    def check(self, text: str, what: str) -> str:
        data = text.encode("utf-8")
        if any(v in data for v in self.values):
            raise VaultError("значение чуть не попало в %s — запись остановлена" % what)
        return text


class Gpg:
    """Обёртка над gpg: симметричный AES256, passphrase через дескриптор 0, агент убивается после операции."""

    def __init__(self, root: Path):
        self.exe = os.environ.get("VAULT_GPG") or shutil.which("gpg")
        if not self.exe:
            raise VaultError("gpg не найден в PATH (или задайте VAULT_GPG)")
        self.homedir = root / ".gnupg"
        self.tmp = root / ".tmp"

    def homedir_arg(self) -> str:
        # gpg из Git for Windows — MSYS-сборка: путь C:\\… в --homedir она считает относительным (замер 05.12.2026).
        if os.name == "nt" and re.search(r"[\\/]usr[\\/]bin[\\/]gpg(\.exe)?$", self.exe, re.I):
            return to_posix(self.homedir)
        return str(self.homedir)

    def _kill_agent(self) -> None:
        """gpg поднимает gpg-agent и может кэшировать фразу — убиваем, чтобы фраза не жила в агенте."""
        gpgconf = str(Path(self.exe).with_name("gpgconf.exe" if os.name == "nt" else "gpgconf"))
        if not os.path.exists(gpgconf):
            return
        try:
            subprocess.run([gpgconf, "--homedir", self.homedir_arg(), "--kill", "gpg-agent"],
                           capture_output=True, timeout=30)
        except Exception:
            pass

    def _run(self, args: list, passphrase: bytes) -> bytes:
        cmd = [self.exe, "--homedir", self.homedir_arg(), "--batch", "--yes", "--quiet",
               "--pinentry-mode", "loopback", "--passphrase-fd", "0"] + args
        try:
            r = subprocess.run(cmd, input=passphrase, capture_output=True, timeout=GPG_TIMEOUT)
        except FileNotFoundError:
            raise VaultError("gpg не запустился") from None
        except subprocess.TimeoutExpired:
            raise VaultError("gpg не ответил за %d с" % GPG_TIMEOUT) from None
        finally:
            self._kill_agent()
        if r.returncode != 0:
            text = r.stderr.decode("utf-8", "replace").lower()
            if "bad session key" in text or "decryption failed" in text:
                raise VaultError("контейнер не открылся: неверная passphrase либо контейнер повреждён")
            if "manipulated" in text:
                raise VaultError("контейнер повреждён (не сошлась контрольная сумма)")
            raise VaultError("gpg завершился с кодом %d (stderr не выводится)" % r.returncode)
        return r.stdout

    def encrypt(self, plain: bytes, passphrase: bytes) -> bytes:
        self.tmp.mkdir(parents=True, exist_ok=True)
        fd, pt = tempfile.mkstemp(dir=str(self.tmp), prefix="pt-")
        ct = pt + ".gpg"
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(plain)
            self._run(["--symmetric", "--cipher-algo", "AES256", "-o", ct, pt], passphrase)
            with open(ct, "rb") as f:
                return f.read()
        finally:
            wipe(pt)
            try:
                os.unlink(ct)
            except OSError:
                pass

    def decrypt(self, blob: bytes, passphrase: bytes) -> bytes:
        self.tmp.mkdir(parents=True, exist_ok=True)
        fd, ct = tempfile.mkstemp(dir=str(self.tmp), prefix="ct-")
        os.close(fd)
        try:
            with open(ct, "wb") as f:
                f.write(blob)
            # Вывод берём только при коде 0: при битой контрольной сумме gpg печатает расшифрованное и код 2.
            return self._run(["--decrypt", ct], passphrase)
        finally:
            try:
                os.unlink(ct)
            except OSError:
                pass


def load_passphrase(path_arg: str, root: Path) -> bytes:
    """Файл (--passphrase-file / VAULT_PASSPHRASE_FILE) либо ввод с клавиатуры. Возвращается в памяти."""
    path = path_arg or os.environ.get("VAULT_PASSPHRASE_FILE")
    if path:
        try:
            data = Path(path).read_bytes().rstrip(b"\r\n")
        except OSError:
            raise VaultError("файл passphrase не читается") from None
        if not data:
            raise VaultError("файл passphrase пуст")
        if root.resolve() in Path(path).resolve().parents:
            raise VaultError("файл passphrase лежит внутри хранилища — так шифрование не имеет смысла")
        return data
    if sys.stdin.isatty():
        pw = getpass.getpass("Passphrase хранилища: ")
        if not pw:
            raise VaultError("пустая passphrase")
        return pw.encode("utf-8")
    raise VaultError("нужна passphrase: --passphrase-file ФАЙЛ (или VAULT_PASSPHRASE_FILE), "
                     "либо запустите в интерактивной сессии")


class Vault:
    def __init__(self, root: Path):
        self.root = root
        self.gpg = Gpg(root)
        self.guard = Guard()
        self.actor = "human"

    # --- файлы ---
    @property
    def manifest_path(self) -> Path:
        return self.root / MANIFEST

    @property
    def hot_env(self) -> Path:
        return self.root / "hot" / ".env"

    def container(self, secret_id: str) -> Path:
        return self.root / "cold" / (secret_id + ".gpg")

    def load_manifest(self) -> dict:
        if not self.manifest_path.exists():
            raise VaultError("это не хранилище: нет manifest.json (сначала init)")
        try:
            data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise VaultError("манифест не читается") from None
        if not isinstance(data, dict) or data.get("schema") != "vault-manifest/1":
            raise VaultError("неизвестная схема манифеста")
        return data

    def entries(self) -> list:
        return self.load_manifest()["secrets"]

    def save_manifest(self, data: dict) -> None:
        text = self.guard.check(json.dumps(data, ensure_ascii=False, indent=2), MANIFEST)
        write_atomic(self.manifest_path, text.encode("utf-8"))

    def journal(self, action: str, secret_id: str = "", version: int = 0, detail: str = "") -> None:
        record = {"ts": now_iso(), "action": action, "id": secret_id, "version": version,
                  "actor": self.actor, "detail": self.guard.check(detail, JOURNAL)}
        text = self.guard.check(json.dumps(record, ensure_ascii=False), JOURNAL) + "\n"
        with open(self.root / JOURNAL, "ab") as f:
            f.write(text.encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())

    def say(self, text: str) -> None:
        print(self.guard.check(text, "stdout"))

    def read_secret(self, entry: dict, passphrase: bytes) -> bytes:
        path = self.container(entry["id"])
        if not path.exists():
            raise VaultError("контейнер %s отсутствует" % entry["id"])
        return self.gpg.decrypt(path.read_bytes(), passphrase)

    # --- init ---
    def init(self) -> None:
        if self.manifest_path.exists():
            raise VaultError("здесь уже есть хранилище (manifest.json)")
        parent = self.root.resolve()
        while True:
            if (parent / ".git").exists():
                raise VaultError("корень хранилища внутри git-репозитория — нельзя; выберите каталог вне репозитория")
            if parent == parent.parent:
                break
            parent = parent.parent
        for sub in ("hot", "cold", "kit", ".tmp", ".gnupg"):
            (self.root / sub).mkdir(parents=True, exist_ok=True)
        write_atomic(self.manifest_path, json.dumps(
            {"schema": "vault-manifest/1", "created": now_iso(), "secrets": []}, ensure_ascii=False, indent=2).encode("utf-8"))
        write_atomic(self.root / JOURNAL, b"")
        self.write_kit()
        self.journal("init", detail="создано хранилище")
        self.say("init: ок")
        self.say("хранилище пустое; дальше: import, затем render")

    def write_kit(self) -> None:
        """kit/ = порядок восстановления + копия самого инструмента (нужен на чистой машине)."""
        here = Path(__file__).resolve().parent
        for src in (here / "kit" / "RESTORE.md", here / "vault.py"):
            if src.exists():
                write_atomic(self.root / "kit" / src.name, src.read_bytes())

    # --- запись одного секрета ---
    def put(self, entry: dict, plain: bytes, passphrase: bytes, action: str) -> None:
        """Шифрует, расшифровывает обратно, сверяет — и только тогда пишет контейнер и манифест."""
        data = self.load_manifest()
        data["secrets"] = [e for e in data["secrets"] if e["id"] != entry["id"]] + [entry]
        blob = self.gpg.encrypt(plain, passphrase)
        if self.gpg.decrypt(blob, passphrase) != plain:
            raise VaultError("сверка после шифрования не сошлась для %s — ничего не записано" % entry["id"])
        write_atomic(self.container(entry["id"]), blob)
        write_atomic(self.root / "cold" / (entry["id"] + ".meta.json"),
                     self.guard.check(json.dumps(entry, ensure_ascii=False, indent=2), "meta").encode("utf-8"))
        self.save_manifest(data)
        self.journal(action, entry["id"], entry["version"], "%s/%s/%s" % (entry["level"], entry["class"], entry["kind"]))
        self.say("%s %s: ок (v%d)" % (action, entry["id"], entry["version"]))

    # --- import ---
    def import_env(self, source: Path, klass: str, replace: bool, passphrase: bytes) -> None:
        try:
            pairs = parse_env(source.read_text(encoding="utf-8"))
        except OSError:
            raise VaultError("файл не читается") from None
        if not pairs:
            raise VaultError("в файле нет строк NAME=VALUE")
        old = {e["id"]: e for e in self.entries()}
        for name, value in pairs:
            if "\n" in value or "\r" in value:
                raise VaultError("%s: многострочное значение не поддерживается" % name)
            if not value:
                raise VaultError("%s: пустое значение" % name)
            self.guard.add(value.encode("utf-8"))
        for name, value in pairs:
            if value[0] in "\"'" or value[-1] in "\"'":
                raise VaultError("%s: значение начинается или заканчивается кавычкой — читатели .env его исказят" % name)
        conflicts = [n for n, _ in pairs if n in old]
        if conflicts and not replace:
            raise VaultError("уже есть в хранилище: %s — для замены нужен --replace (ничего не записано)"
                             % ", ".join(conflicts))
        plan = pairs if replace else [(n, v) for n, v in pairs if n not in old]
        if not plan:
            self.say("import: новых имён нет")
            return
        ts = now_iso()
        for name, value in plan:
            prev = old.get(name)
            entry = {"id": name, "level": "hot", "kind": "env", "class": klass,
                     "version": prev["version"] + 1 if prev else 1,
                     "created": prev["created"] if prev else ts, "rotated": ts}
            self.put(entry, value.encode("utf-8"), passphrase, "replace" if prev else "import")

    def import_file(self, secret_id: str, source: Path, klass: str, replace: bool, passphrase: bytes) -> None:
        if not ID_RE.match(secret_id or ""):
            raise VaultError("--id: роль из латиницы, цифр, точки, дефиса, подчёркивания (до 64 знаков)")
        try:
            plain = source.read_bytes()
        except OSError:
            raise VaultError("файл не читается") from None
        if not plain:
            raise VaultError("файл пуст")
        prev = next((e for e in self.entries() if e["id"] == secret_id), None)
        if prev and not replace:
            raise VaultError("%s уже есть в хранилище — для замены нужен --replace (ничего не записано)" % secret_id)
        ts = now_iso()
        entry = {"id": secret_id, "level": "cold", "kind": "file", "class": klass, "filename": source.name,
                 "version": prev["version"] + 1 if prev else 1,
                 "created": prev["created"] if prev else ts, "rotated": ts}
        self.put(entry, plain, passphrase, "replace" if prev else "import")

    # --- чтение ---
    def render(self, passphrase: bytes) -> None:
        lines = ["# Порождено vault render — руками не править; исходник — cold/*.gpg", "# " + now_iso()]
        count = 0
        for entry in self.entries():
            if entry["level"] != "hot" or entry["kind"] != "env":
                continue
            value = self.read_secret(entry, passphrase).decode("utf-8")
            self.guard.add(value.encode("utf-8"))
            lines.append(entry["id"] + "=" + value)
            count += 1
        write_atomic(self.hot_env, ("\n".join(lines) + "\n").encode("utf-8"))
        self.journal("render", detail="записей: %d" % count)
        self.say("render: ок, записей %d → hot/.env" % count)

    def check_containers(self, passphrase: bytes) -> int:
        """Каждый контейнер открывается. Печатает по одному имени на строку, возвращает число проблем."""
        problems = 0
        ids = set()
        for entry in self.entries():
            name = entry["id"]
            ids.add(name)
            try:
                self.read_secret(entry, passphrase)
                self.say("открывается  %s  v%d  %s/%s" % (name, entry["version"], entry["level"], entry["class"]))
            except VaultError as ex:
                self.say("ПРОБЛЕМА     %s  %s" % (name, ex))
                problems += 1
        for path in sorted((self.root / "cold").glob("*.gpg")):
            if path.stem not in ids:
                self.say("ПРОБЛЕМА     %s  контейнер без записи в манифесте" % path.stem)
                problems += 1
        return problems

    def verify(self, passphrase: bytes) -> int:
        problems = self.check_containers(passphrase)
        hot = {}
        if self.hot_env.exists():
            hot = dict(parse_env(self.hot_env.read_text(encoding="utf-8")))
        for entry in self.entries():
            if entry["level"] != "hot" or entry["kind"] != "env":
                continue
            name = entry["id"]
            try:
                plain = self.read_secret(entry, passphrase)
            except VaultError:
                continue  # уже посчитано выше
            self.guard.add(plain)
            if name not in hot:
                self.say("ПРОБЛЕМА     %s  нет в hot/.env (нужен render)" % name)
                problems += 1
            elif hot[name].encode("utf-8") != plain:
                self.say("ПРОБЛЕМА     %s  в hot/.env другое значение (нужен render)" % name)
                problems += 1
            else:
                self.say("совпадает    %s  с hot/.env" % name)
        total = len(self.entries())
        self.journal("verify", detail="записей: %d, проблем: %d" % (total, problems))
        self.say("verify: записей %d, проблем %d" % (total, problems))
        return problems

    # --- копии ---
    BUNDLE_FILES = (MANIFEST, JOURNAL)

    def copy_bundle(self, other: Path) -> None:
        for name in self.BUNDLE_FILES:
            write_atomic(other / name, (self.root / name).read_bytes())
        for sub in ("cold", "kit"):
            for path in sorted((self.root / sub).iterdir()):
                if path.is_file():
                    write_atomic(other / sub / path.name, path.read_bytes())

    def export(self, dest: Path) -> None:
        if self.root.resolve() in (dest.resolve(),) or self.root.resolve() in dest.resolve().parents:
            raise VaultError("носитель не может быть внутри хранилища")
        if dest.exists() and any(dest.iterdir()):
            raise VaultError("каталог выгрузки не пуст")
        self.entries()
        self.copy_bundle(dest)
        count = len(self.entries())
        self.journal("export", detail="записей: %d" % count)
        self.say("export: ок, записей %d, открытого текста в выгрузке нет" % count)

    def restore(self, source: Path, passphrase: bytes) -> int:
        if not (source / MANIFEST).exists():
            raise VaultError("в каталоге нет манифеста — это не выгрузка хранилища")
        if self.manifest_path.exists():
            raise VaultError("здесь уже есть хранилище; восстановление — в новый пустой корень")
        self.init()
        Vault(source).copy_bundle(self.root)
        problems = self.check_containers(passphrase)
        total = len(self.entries())
        self.journal("restore", detail="записей: %d, проблем: %d" % (total, problems))
        self.say("restore: записей %d, проблем %d; дальше — render" % (total, problems))
        return problems

    # --- ротация и запуск ---
    def rotate(self, secret_id: str, source: Path, passphrase: bytes) -> None:
        entry = dict(next((e for e in self.entries() if e["id"] == secret_id), None) or {})
        if not entry:
            raise VaultError("в манифесте нет %s (список: manifest)" % secret_id)
        try:
            plain = source.read_bytes()
        except OSError:
            raise VaultError("файл не читается") from None
        if entry["kind"] == "env":
            plain = plain.rstrip(b"\r\n")
            text = plain.decode("utf-8")
            if not text or "\n" in text or "\r" in text:
                raise VaultError("%s: значение пустое или многострочное" % secret_id)
            if text[0] in "\"'" or text[-1] in "\"'":
                raise VaultError("%s: значение начинается или заканчивается кавычкой" % secret_id)
            plain = text.encode("utf-8")
            self.guard.add(plain)
        elif not plain:
            raise VaultError("файл пуст")
        entry["version"] += 1
        entry["rotated"] = now_iso()
        self.put(entry, plain, passphrase, "rotate")
        if entry["level"] == "hot":
            self.say("rotate: выполните render — в hot/.env ещё старое значение")

    def run(self, secret_id: str, env_name: str, cmd: list, passphrase: bytes) -> int:
        if not ENV_NAME_RE.match(env_name):
            raise VaultError("--env: имя переменной из латиницы, цифр и подчёркивания")
        entry = next((e for e in self.entries() if e["id"] == secret_id), None)
        if not entry:
            raise VaultError("в манифесте нет %s (список: manifest)" % secret_id)
        if entry["kind"] != "env":
            raise VaultError("run работает только для секрета вида NAME=VALUE; файл целиком доставайте через gpg (kit/RESTORE.md)")
        value = self.read_secret(entry, passphrase).decode("utf-8")
        self.guard.add(value.encode("utf-8"))
        env = os.environ.copy()
        env[env_name] = value
        self.journal("run", secret_id, entry["version"], "env " + env_name)
        return subprocess.run(cmd, env=env).returncode


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Хранилище секретов (прототип этапа 0, gpg-симметрично)")
    ap.add_argument("--root", default=os.environ.get("VAULT_ROOT"),
                    help="корень хранилища (или VAULT_ROOT); без него ничего не создаётся")
    sub = ap.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--passphrase-file", default="", help="файл с passphrase (или VAULT_PASSPHRASE_FILE)")
    common.add_argument("--actor", default="human", help="кто выполняет (для журнала)")
    sub.add_parser("init")
    sub.add_parser("manifest")
    sub.add_parser("journal")
    p = sub.add_parser("import", parents=[common])
    p.add_argument("--from", dest="source", required=True)
    p.add_argument("--cold", action="store_true", help="файл целиком (холодный уровень)")
    p.add_argument("--id", default="", help="роль секрета (для --cold)")
    p.add_argument("--class", dest="klass", default="K1", choices=CLASSES)
    p.add_argument("--replace", action="store_true", help="разрешить замену существующих")
    sub.add_parser("render", parents=[common])
    sub.add_parser("verify", parents=[common])
    p = sub.add_parser("export")
    p.add_argument("--to", required=True)
    p = sub.add_parser("restore", parents=[common])
    p.add_argument("--from", dest="source", required=True)
    p = sub.add_parser("rotate", parents=[common])
    p.add_argument("secret_id")
    p.add_argument("--from", dest="source", required=True)
    p = sub.add_parser("run", parents=[common])
    p.add_argument("--secret", required=True)
    p.add_argument("--env", required=True)
    # имя `command`, не `cmd`: иначе список затирает имя подкоманды и run молча выходит с кодом 0
    p.add_argument("command", nargs=argparse.REMAINDER)
    a = ap.parse_args(argv)

    if not a.root:
        print("Нужен --root КАТ (или переменная VAULT_ROOT). По умолчанию ничего не создаётся.", file=sys.stderr)
        return 2
    try:
        v = Vault(Path(a.root))
        v.actor = a.actor if hasattr(a, "actor") else "human"
        if a.cmd == "init":
            v.init()
        elif a.cmd == "manifest":
            for e in v.entries():
                v.say("%-28s %-4s %-4s %-3s v%-3d ротация %s" % (
                    e["id"], e["level"], e["kind"], e["class"], e["version"], e["rotated"]))
        elif a.cmd == "journal":
            path = v.root / JOURNAL
            if v.manifest_path.exists() and path.exists():
                for line in path.read_text(encoding="utf-8").splitlines():
                    v.say(line)
        elif a.cmd == "export":
            v.export(Path(a.to))
        else:
            pw = load_passphrase(a.passphrase_file, v.root)
            if a.cmd == "import":
                if a.cold:
                    v.import_file(a.id, Path(a.source), a.klass, a.replace, pw)
                else:
                    v.import_env(Path(a.source), a.klass, a.replace, pw)
            elif a.cmd == "render":
                v.render(pw)
            elif a.cmd == "verify":
                return 1 if v.verify(pw) else 0
            elif a.cmd == "restore":
                return 1 if v.restore(Path(a.source), pw) else 0
            elif a.cmd == "rotate":
                v.rotate(a.secret_id, Path(a.source), pw)
            elif a.cmd == "run":
                cmd = list(a.command)
                if cmd and cmd[0] == "--":
                    cmd = cmd[1:]
                if not cmd:
                    print("Нужна команда после --", file=sys.stderr)
                    return 2
                return v.run(a.secret, a.env, cmd, pw)
    except VaultError as ex:
        print("ОШИБКА: %s" % ex, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
