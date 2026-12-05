"""Всё секретное в базу за один ввод мастер-пароля: файлы и ключи, затем временный токен стенда.

Открывается в своём окне (setup.cmd). Дмитрий вводит мастер-пароль один раз, дальше скрипт
сам: SSH-ключи и файлы доступа — вложениями, доступ к панели — при первом запуске спрашивает
и хранит в базе, токен выпускается и пишется в хранилище дашборда. Переменная окружения
не трогается (открытый текст). Исходники не удаляются и не меняются.
"""
import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import import_files  # noqa: E402
import sc_token  # noqa: E402
from kpcli import DEFAULT_CLI, Base, StoreError  # noqa: E402

DEFAULT_LOG = str(Path.home() / "KeePass" / "setup.log")


def run(db, password, config, cli_path=DEFAULT_CLI, plan=None, ask_secret=None, ask_line=None, tell=print):
    ask_secret, ask_line = ask_secret or getpass.getpass, ask_line or input
    base = Base(db, password, cli_path)
    base.check()
    cfg = sc_token.load_config(config)
    store = sc_token.load_store(cfg["store_dir"])
    plan = import_files.LOCAL_PLAN if plan is None else plan
    tell("Шаг 1 из 2. Файлы и ключи.")
    skipped = import_files.transfer(base, import_files.load_local_plan(plan, tell), tell)
    tell("\nШаг 2 из 2. Временный токен стенда (переменная окружения не трогается).")
    sc_token.issue(cfg, store, base, no_env=True, ask_secret=ask_secret, ask_line=ask_line, tell=tell)
    return skipped


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Файлы, ключи и временный токен стенда — в базу за один мастер-пароль")
    ap.add_argument("--db", default=import_files.DEFAULT_DB, help="путь к базе .kdbx")
    ap.add_argument("--config", default=str(sc_token.DEFAULT_CONFIG), help="файл настроек токена")
    ap.add_argument("--cli", default=DEFAULT_CLI, help="путь к keepassxc-cli.exe")
    ap.add_argument("--log", default=DEFAULT_LOG, help="куда писать отчёт без значений (по умолчанию C:\\Users\\madm\\KeePass\\setup.log)")
    args = ap.parse_args(argv)
    log = Path(args.log)
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("w", encoding="utf-8") as report:

            def tell(text):
                print(text)
                report.write(str(text) + "\n")
                report.flush()

            try:
                password = getpass.getpass("Мастер-пароль базы (ввод не отображается): ")
                run(args.db, password, args.config, args.cli, ask_secret=getpass.getpass, tell=tell)
                password = None
                tell("\nГОТОВО. Окно можно закрыть; исходники на месте, ничего не удалено.")
            except (StoreError, sc_token.ToolError) as exc:
                tell(f"\nОШИБКА: {exc}")
                return 1
    except OSError as exc:
        print(f"Не удалось писать отчёт {log}: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
