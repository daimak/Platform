"""Перенос секретов из `.env` в базу KeePassXC так, чтобы значения нигде не печатались.

Скрипт запускается в отдельном окне: мастер-пароль вводится там (getpass), в базу
значения уходят через канал `keepassxc-cli`, а не через командную строку. На экран
выводятся только имена ключей и итог сверки. Сам `.env` не удаляется и не меняется.

    python tools/keepass/import_env.py --db C:\\Users\\madm\\KeePass\\platform.kdbx
    python tools/keepass/import_env.py --db ... --check      # только сверка, без записи

Каждый ключ `NAME=VALUE` становится записью `NAME` в группе `--group`
(по умолчанию `Platform/.env`); значение — поле Password записи. Существующая
запись обновляется.
"""
import argparse
import getpass
import os
import subprocess
import sys
from pathlib import Path

DEFAULT_CLI = str(Path(os.environ.get("LOCALAPPDATA", r"C:\Users\madm\AppData\Local"))
                  / "Programs" / "KeePassXC" / "KeePassXC-2.8.0-x64" / "keepassxc-cli.exe")
DEFAULT_ENV = r"C:\Work\Platform\Workspace\.env"
DEFAULT_GROUP = "Platform/.env"


def parse_env(text):
    """`KEY=VALUE` построчно; кавычки снимаются, комментарии и пустые строки пропускаются."""
    pairs = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        name, value = line.split("=", 1)
        name, value = name.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        if name:
            pairs.append((name, value))
    return pairs


def cli(cli_path, password, args, lines=()):
    """Первым через канал всегда идёт мастер-пароль, дальше — то, что спрашивает команда."""
    data = "\n".join([password, *lines]) + "\n"
    run = subprocess.run([cli_path, *args], input=data.encode("utf-8"), capture_output=True)
    out = run.stdout.decode("utf-8", "replace")
    err = run.stderr.decode("utf-8", "replace")
    return run.returncode, out, err


def last_line(text):
    lines = [ln for ln in text.splitlines() if ln.strip()]
    return lines[-1] if lines else ""


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Перенос секретов из .env в KeePassXC")
    ap.add_argument("--db", required=True, help="путь к базе .kdbx")
    ap.add_argument("--from", dest="src", default=DEFAULT_ENV, help="файл .env (по умолчанию Workspace/.env)")
    ap.add_argument("--group", default=DEFAULT_GROUP, help="группа в базе, через /")
    ap.add_argument("--cli", default=DEFAULT_CLI, help="путь к keepassxc-cli.exe")
    ap.add_argument("--check", action="store_true", help="только сверить записи с .env, ничего не записывая")
    a = ap.parse_args()

    if not Path(a.cli).is_file():
        sys.exit(f"Не найден keepassxc-cli: {a.cli}")
    if not Path(a.db).is_file():
        sys.exit(f"Не найдена база: {a.db}")
    if not Path(a.src).is_file():
        sys.exit(f"Не найден источник: {a.src}")

    pairs = parse_env(Path(a.src).read_text(encoding="utf-8-sig"))
    if not pairs:
        sys.exit("В источнике нет ни одной строки NAME=VALUE")
    names = [n for n, _ in pairs]
    duplicates = sorted({n for n in names if names.count(n) > 1})
    if duplicates:  # в базе одна запись на имя — сравниваем с последним значением
        pairs = list(dict(pairs).items())

    print(f"Источник: {a.src}")
    print(f"База:     {a.db}")
    print(f"Группа:   {a.group or '(корень)'}")
    print(f"Режим:    {'только сверка' if a.check else 'перенос и сверка'}")
    print(f"Ключей в источнике: {len(names)}")
    if duplicates:
        print(f"ВНИМАНИЕ, повторяются (взято последнее значение): {', '.join(duplicates)}")
    print("Имена: " + ", ".join(n for n, _ in pairs))
    print()

    password = getpass.getpass("Мастер-пароль базы (ввод не отображается): ")

    # любая команда вскрывает неверный пароль до того, как что-то начнём менять
    rc, _, err = cli(a.cli, password, ["ls", "-q", a.db])
    if rc != 0:
        sys.exit(f"\nБаза не открылась (неверный пароль или повреждённый файл). {err.strip()}")

    if not a.check:
        prefix = ""
        for level in [p for p in a.group.split("/") if p]:
            prefix = f"{prefix}/{level}" if prefix else level
            cli(a.cli, password, ["mkdir", "-q", a.db, prefix])  # существует — хорошо, ошибка не важна

    failures = 0
    for name, value in pairs:
        entry = f"{a.group}/{name}" if a.group else name
        notes = f"Перенесено из {Path(a.src).name} скриптом import_env.py"
        if not a.check:
            rc, _, err = cli(a.cli, password, ["add", "-q", "-p", "--notes", notes, a.db, entry], [value, value])
            if rc != 0:  # запись уже есть — обновляем
                rc, _, err = cli(a.cli, password, ["edit", "-q", "-p", a.db, entry], [value, value])
            if rc != 0:
                failures += 1
                # на случай, если CLI процитирует канал в своей ошибке
                print(f"  {name}: НЕ ЗАПИСАНО — {err.replace(value, '***').strip() or 'код ' + str(rc)}")
                continue
        rc, out, _ = cli(a.cli, password, ["show", "-q", "-s", "-a", "Password", a.db, entry])
        same = rc == 0 and last_line(out) == value
        if not same:
            failures += 1
        print(f"  {name}: {'записано, сверка ок' if (same and not a.check) else 'совпадает' if same else 'НЕ СОВПАДАЕТ с источником'}")

    print()
    rc, out, _ = cli(a.cli, password, ["ls", "-q", "-R", a.db])
    print("Содержимое базы (только имена):")
    print(out.strip() or "(пусто)")
    print()
    if a.check:
        print("Сверка закончена, база не менялась." if not failures else f"Расхождений: {failures}")
    else:
        print(f"Перенос закончен, расхождений: {failures}. Источник {a.src} НЕ удалён.")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
