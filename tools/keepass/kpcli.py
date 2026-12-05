"""Обёртка над keepassxc-cli: мастер-пароль и значения уходят в канал, а не в командную строку.

CLI 2.8.0 не знает `--pw-stdin`: обычный запрос пароля читается из канала, первым идёт
мастер-пароль, дальше — то, о чём спрашивает команда (пароль записи дважды).
"""
import os
import subprocess
from pathlib import Path

DEFAULT_CLI = str(Path(os.environ.get("LOCALAPPDATA", r"C:\Users\madm\AppData\Local"))
                  / "Programs" / "KeePassXC" / "KeePassXC-2.8.0-x64" / "keepassxc-cli.exe")


class StoreError(Exception):
    pass


def run(cli_path, password, args, lines=()):
    data = "\n".join([password, *lines]) + "\n"
    process = subprocess.run([str(cli_path), *args], input=data.encode("utf-8"), capture_output=True)
    out = process.stdout.decode("utf-8", "replace")
    err = process.stderr.decode("utf-8", "replace")
    return process.returncode, out, err


def last_line(text):
    lines = [ln for ln in text.splitlines() if ln.strip()]
    return lines[-1] if lines else ""


class Base:
    """Открытая база: значения лежат в поле Password, потому что CLI печатает их только по `-s`."""

    def __init__(self, db, password, cli_path=DEFAULT_CLI):
        if not Path(cli_path).is_file():
            raise StoreError(f"Не найден keepassxc-cli: {cli_path}")
        if not Path(db).is_file():
            raise StoreError(f"Не найдена база: {db}")
        self.db = str(db)
        self.cli_path = str(cli_path)
        self.password = password
        self._secrets = [password] if password else []

    def hide(self, value):
        """Зарегистрировать значение, чтобы оно не попало в сообщения об ошибках."""
        if value and value not in self._secrets:
            self._secrets.append(value)

    def redact(self, text):
        for secret in sorted(self._secrets, key=len, reverse=True):
            text = text.replace(secret, "***")
        return text

    def _run(self, args, lines=()):
        code, out, err = run(self.cli_path, self.password, args, lines)
        return code, out, self.redact(err)

    def check(self):
        code, _, err = self._run(["ls", "-q", self.db])
        if code != 0:
            raise StoreError(f"База не открылась (неверный пароль или повреждённый файл). {err.strip()}")

    def _group(self, entry):
        """Группы создаём по одному уровню: mkdir не строит вложенные пути."""
        prefix = ""
        for level in entry.split("/")[:-1]:
            prefix = f"{prefix}/{level}" if prefix else level
            self._run(["mkdir", "-q", self.db, prefix])

    def get(self, entry, attribute="Password"):
        """Значение поля или None, если записи нет."""
        code, out, err = self._run(["show", "-q", "-s", "-a", attribute, self.db, entry])
        if code != 0:
            return None
        return last_line(out)

    def set(self, entry, value, username=None, notes=None):
        """Создать запись; существующую заменить целиком (заметка обновляется тоже)."""
        self.hide(value)
        self._group(entry)
        self._run(["rm", "-q", self.db, entry])  # нет записи — не страшно
        args = ["add", "-q", "-p", "--notes", notes or ""]
        if username:
            self.hide(username)
            args += ["-u", username]
        code, _, err = self._run(args + [self.db, entry], [value, value])
        if code != 0:
            raise StoreError(f"Не удалось записать «{entry}». {err.strip() or 'код ' + str(code)}")
        if self.get(entry) != value:
            raise StoreError(f"Сверка не прошла: «{entry}» читается из базы иначе, чем записано.")


def ask_password(prompt="Мастер-пароль базы (ввод не отображается): "):
    import getpass
    return getpass.getpass(prompt)
