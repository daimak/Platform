"""Перенос в базу KeePassXC секретов, лежащих открыто: файлы — вложениями, значения из кода — записями.

Запускается в отдельном окне (import_files.cmd): мастер-пароль вводится там (getpass).
Исходники не удаляются и не меняются — вычищать их будем после перевода работы на secman.

В базу попадают:
  * файлы целиком — вложением с именем файла (запись — в поле Password пусто);
  * значение переменной из исходника — в поле Password записи.
Выводит только имена и итог сверки; значения и содержимое файлов не печатает.

Дополнительно можно перечислить файлы в import_files.local.json рядом со скриптом
(в git не попадает): список объектов {"entry", "path", "notes"?, "same_as"?} —
entry как «Группа/запись», path — файл, same_as — файл, с которым сверить;
совпал — не записывается второй раз.
"""
import argparse
import getpass
import hashlib
import json
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kpcli import DEFAULT_CLI, Base, StoreError  # noqa: E402

HOME = Path.home()
DEFAULT_DB = r"C:\Users\madm\KeePass\platform.kdbx"
LOCAL_PLAN = Path(__file__).resolve().parent / "import_files.local.json"

# «Группа/запись», путь к файлу, заметка
FILES = [
    ("Файлы доступа/kube config", HOME / ".kube" / "config", "Файл целиком. На месте: ~/.kube/config."),
    ("Файлы доступа/Docker config.json", HOME / ".docker" / "config.json", "Файл целиком. На месте: ~/.docker/config.json."),
    ("Файлы доступа/Claude credentials.json", HOME / ".claude" / ".credentials.json", "Файл целиком. На месте: ~/.claude/.credentials.json."),
]


def ssh_private_keys():
    """Приватные ключи в ~/.ssh: файлы без расширения, у которых есть парный .pub."""
    folder = HOME / ".ssh"
    if not folder.is_dir():
        return []
    found = []
    for path in sorted(folder.iterdir()):
        if path.is_file() and path.suffix == "" and path.with_name(path.name + ".pub").is_file():
            found.append((f"SSH ключи/{path.name}", path, f"Приватный ключ SSH. На месте: ~/.ssh/{path.name}."))
    return found
# «Группа/запись», исходник, имя переменной, заметка. Сейчас пусто: утренняя опись сочла
# ключами строку server.py с путём к SSH-ключу и комментарий в pilot.py — оба не секреты.
VALUES = []


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def find_literal(source, name):
    """Последнее присваивание строковой переменной: (значение, номер строки) или (None, None)."""
    text = Path(source).read_text(encoding="utf-8", errors="replace")
    pattern = re.compile(rf'^\s*{re.escape(name)}\s*=\s*(["\'])(.*?)\1\s*$', re.M)
    matches = list(pattern.finditer(text))
    if not matches:
        return None, None
    match = matches[-1]
    return match.group(2), text.count("\n", 0, match.start()) + 1


def put_file(base, entry, path, notes, tell):
    data = Path(path).read_bytes()
    base.hide(data.decode("utf-8", "replace"))
    base.set(entry, "", notes=f"{notes} Вложение: {Path(path).name}.")
    code, _, err = base._run(["attachment-import", "-q", "-f", base.db, entry, Path(path).name, str(path)])
    if code != 0:
        raise StoreError(f"Не удалось вложить «{entry}». {err.strip() or 'код ' + str(code)}")
    # сверка: выгружаем вложение во временный файл вне репозитория и сравниваем байты
    with tempfile.TemporaryDirectory() as tmp:
        back = Path(tmp) / "back"
        code, _, err = base._run(["attachment-export", "-q", base.db, entry, Path(path).name, str(back)])
        if code != 0:
            raise StoreError(f"Сверка «{entry}»: вложение не выгружается. {err.strip() or 'код ' + str(code)}")
        same = back.read_bytes() == data
    tell(f"  {entry}: {len(data)} байт, записано, сверка {'ок' if same else 'НЕ ПРОШЛА'}")
    if not same:
        raise StoreError(f"Сверка «{entry}» не прошла.")


def put_value(base, entry, source, name, notes, tell):
    if not Path(source).is_file():
        tell(f"  {entry}: нет исходника — пропуск")
        return None
    value, line = find_literal(source, name)
    if value is None:
        tell(f"  {entry}: {name} в исходнике не найдена — пропуск")
        return None
    base.set(entry, value, notes=f"{notes} Откуда: {source}, строка {line}.")
    tell(f"  {entry}: записано, сверка ок (строка {line})")
    return value


def load_local_plan(path, tell):
    if not Path(path).is_file():
        return []
    try:
        plan = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except ValueError as exc:
        raise StoreError(f"{Path(path).name} — не JSON: {exc}") from None
    return plan


def transfer(base, plan, tell=print, builtins=True):
    """Перенести всё в открытую базу; возвращает число пропущенных пунктов.

    builtins=False — только пункты плана (для чужой базы, например рабочей задачи работодателя).
    """
    files = ssh_private_keys() + FILES if builtins else []
    values = VALUES if builtins else []
    tell(f"\nИсточник: файлы и исходники на этой машине. Пунктов: {len(files) + len(values) + len(plan)}")
    skipped = 0
    for entry, path, notes in files:
        if not Path(path).is_file():
            tell(f"  {entry}: нет файла — пропуск")
            skipped += 1
            continue
        put_file(base, entry, path, notes, tell)
    for entry, source, name, notes in values:
        if put_value(base, entry, source, name, notes, tell) is None:
            skipped += 1
    for item in plan:
        path, same_as = item.get("path"), item.get("same_as")
        if not item.get("entry") or not path:
            tell("  пункт без entry или path — пропуск")
            skipped += 1
            continue
        if not Path(path).is_file():
            tell(f"  {item['entry']}: нет файла — пропуск")
            skipped += 1
            continue
        if same_as and Path(same_as).is_file() and digest(path) == digest(same_as):
            tell(f"  {item['entry']}: совпадает с {Path(same_as).name} из {Path(same_as).parent} — второй раз не записывается")
            continue
        put_file(base, item["entry"], item["path"], item.get("notes", ""), tell)
    tell(f"\nПеренос закончен, пропущено: {skipped}. Исходники НЕ удалены и не изменены.")
    return skipped


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Перенос лежащих открыто секретов в KeePassXC")
    ap.add_argument("--db", default=DEFAULT_DB, help="путь к базе .kdbx (по умолчанию C:\\Users\\madm\\KeePass\\platform.kdbx)")
    ap.add_argument("--cli", default=DEFAULT_CLI, help="путь к keepassxc-cli.exe")
    ap.add_argument("--plan", default=str(LOCAL_PLAN), help="файл с дополнительными пунктами (по умолчанию import_files.local.json рядом со скриптом)")
    ap.add_argument("--only-plan", action="store_true", help="переносить только пункты из --plan, без встроенного набора Платформы")
    args = ap.parse_args(argv)
    try:
        plan = load_local_plan(args.plan, print)
        password = getpass.getpass("Мастер-пароль базы (ввод не отображается): ")
        base = Base(args.db, password, args.cli)
        base.check()
        transfer(base, plan, builtins=not args.only_plan)
    except StoreError as exc:
        print(f"\nОШИБКА: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
