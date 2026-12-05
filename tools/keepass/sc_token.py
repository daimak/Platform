"""Временный токен облака для стенда: выпуск, проверка, шифрованное хранение.

Заменяет ручной ежедневный выпуск. Вводится только мастер-пароль базы KeePassXC:
доступ к панели (логин, пароль, номер аккаунта, проект) лежит в базе — при первом
запуске инструмент спросит его один раз и сохранит сам. Дальше:

  1. токен выпускается тем же запросом к API, что и раньше;
  2. проверяется, что токен видит проект, а не только внешнюю сеть;
  3. шифрованным пишется в хранилище дашборда (Windows DPAPI) — напрямую его же модулем,
     дашборд для этого запущен быть не должен;
  4. факт выпуска и срок действия записываются в базу;
  5. если не указан --no-env — токен кладётся в переменную окружения пользователя.

    sc_token.cmd              выпустить и сохранить токен
    sc_token.cmd --status     действующий ли сохранённый токен, ничего не менять
    sc_token.cmd --no-env     то же, но переменную окружения не трогать
    sc_token.cmd --reset-creds  заново спросить доступ к панели (например, пароль сменили)

Адреса API, путь к хранилищу и прочее — в sc_token.local.json (в git не попадает,
образец — sc_token.example.json). Значения токена и паролей никогда не печатаются.
"""
import argparse
import ctypes
import datetime
import getpass
import importlib.util
import json
import sys
import urllib.error
import urllib.request
import winreg
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kpcli import DEFAULT_CLI, Base, StoreError, ask_password  # noqa: E402

HERE = Path(__file__).resolve().parent
DEFAULT_CONFIG = HERE / "sc_token.local.json"
REQUIRED = ("auth_url", "api_url", "exclude_network", "store_dir")
DEFAULT_DB = r"C:\Users\madm\KeePass\platform.kdbx"
ENTRIES = {
    "login": "Облако: логин панели",
    "account": "Облако: номер аккаунта",
    "project": "Облако: имя проекта",
    "password": "Облако: пароль панели",
    "token": "Облако: временный токен",
}
NOTES = {
    "login": "Логин личного кабинета облачного провайдера стенда.",
    "account": "Номер аккаунта (account_id) в панели.",
    "project": "Имя проекта, в рамках которого выпускается временный токен.",
    "password": "Пароль личного кабинета. Сменили — запустите sc_token.cmd --reset-creds.",
}
CREDS = ("login", "account", "project", "password")


class ToolError(Exception):
    pass


def load_config(path):
    if not Path(path).is_file():
        raise ToolError(f"Нет файла настроек {path}. Скопируйте sc_token.example.json в sc_token.local.json и заполните.")
    try:
        cfg = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except ValueError as exc:
        raise ToolError(f"Файл настроек {path} — не JSON: {exc}") from None
    missing = [key for key in REQUIRED if not cfg.get(key)]
    if missing:
        raise ToolError(f"В файле настроек {path} не заполнено: {', '.join(missing)}.")
    cfg.setdefault("group", "Стенд")
    cfg.setdefault("env_name", "SC_TOKEN")
    cfg.setdefault("lifetime_hours", 24)
    return cfg


def load_store(store_dir):
    """Модуль хранилища дашборда (token_store.py) подключается с его настоящего места, без копии кода."""
    path = Path(store_dir) / "token_store.py"
    if not path.is_file():
        raise ToolError(f"Не найден {path} — хранилище дашборда не обнаружено.")
    spec = importlib.util.spec_from_file_location("dashboard_token_store", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def api(method, url, body=None, token=None):
    """Возвращает (код, заголовки, тело). Ответ без связи — ошибка, ответ с отказом — обычный код."""
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["X-Auth-Token"] = token
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status, response.headers, response.read()
    except urllib.error.HTTPError as exc:
        with exc:
            return exc.code, exc.headers, exc.read()
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", None)
        raise ToolError(f"Нет связи с API ({type(reason).__name__ if reason is not None else 'URLError'}).") from None
    except OSError as exc:
        raise ToolError(f"Нет связи с API ({type(exc).__name__}).") from None


def ask_secret_box(prompt):
    """Пароль через обычное окошко: вставка правой кнопкой в консоли портит крайние символы.

    Вставка — по физической клавише V (keycode не зависит от раскладки: на русской Ctrl+V даёт Ctrl-м
    и стандартная привязка Tk не срабатывает) или Shift+Insert. Под полем видно число введённых символов.
    """
    try:
        import tkinter
    except ImportError:
        return None
    value = []

    def done(event=None):
        if not entry.get():
            hint.config(text="Поле пустое: вставь пароль (Ctrl+V или Shift+Insert) и нажми Enter.", fg="#b00")
            return "break"
        value.append(entry.get())
        box.destroy()

    def paste(event):
        if (event.keycode == 86 and event.state & 0x0004) or (event.keycode == 45 and event.state & 0x0001):
            entry.event_generate("<<Paste>>")
            return "break"

    def count(event=None):
        hint.config(text=f"Введено символов: {len(entry.get())}", fg="#555")

    box = tkinter.Tk()  # сама форма: скрытый родитель + дочернее окно в консольном процессе окно не создавали
    box.title("Пароль личного кабинета")
    box.attributes("-topmost", True)
    tkinter.Label(box, text=prompt, justify="left", anchor="w").pack(padx=14, pady=(12, 4))
    entry = tkinter.Entry(box, show="*", width=44)
    entry.pack(padx=14, pady=4, fill="x")
    hint = tkinter.Label(box, text="Вставь из буфера Ctrl+V (на любой раскладке) или Shift+Insert, затем Enter.",
                         fg="#555", anchor="w")
    hint.pack(padx=14, pady=(0, 12), fill="x")
    entry.bind("<Return>", done)
    entry.bind("<Key>", paste)
    entry.bind("<KeyRelease>", count)
    entry.bind("<<Paste>>", lambda e: box.after(10, count))
    box.protocol("WM_DELETE_WINDOW", done)
    entry.focus_set()
    box.mainloop()
    return value[0] if value else None


def issue_token(cfg, creds):
    """Пароль пробуется как есть, затем без крайних пробелов и переносов (их добавляет вставка)."""
    account = creds["account"]
    attempts = [creds["password"]]
    trimmed = creds["password"].strip()
    if trimmed and trimmed != creds["password"]:
        attempts.append(trimmed)
    code, headers, raw, reason = 0, {}, b"", ""
    for index, password in enumerate(attempts):
        body = {"auth": {
            "identity": {"methods": ["password"],
                         "password": {"user": {"name": creds["login"], "domain": {"name": account},
                                               "password": password}}},
            "scope": {"project": {"name": creds["project"], "domain": {"name": account}}},
        }}
        code, headers, raw = api("POST", cfg["auth_url"], body)
        token = headers.get("X-Subject-Token")
        if code == 201 and token:
            expires = ""
            try:
                expires = str(json.loads(raw.decode("utf-8")).get("token", {}).get("expires_at") or "")
            except (ValueError, AttributeError):
                pass
            return token, expires, index
    hint = " Логин, номер аккаунта или пароль неверны." if code in (400, 401) else ""
    try:
        reason = str(json.loads(raw.decode("utf-8")).get("error", {}).get("message") or "").strip()
    except (ValueError, AttributeError):
        pass
    if reason:
        hint += f" Ответ API: {reason[:200]}."
    password = creds["password"]
    odd = sum(1 for ch in password if not (ch.isascii() and ch.isprintable()))
    shape = (f" Сводка без значений: пароль {len(password)} символов, не-латинских среди них: {odd}"
             + (" — похоже на русскую раскладку, проверьте пароль." if odd else "")
             + f"; логин {len(creds['login'])} символов, «@» в нём: {creds['login'].count('@')}"
             + f"; номер аккаунта {'только цифры' if creds['account'].isdigit() else 'с не-цифрами'} ({len(creds['account'])})"
             + f"; имя проекта {len(creds['project'])} символов.")
    raise ToolError(f"Токен не выдан (HTTP {code}).{hint}{shape}")


def list_networks(cfg, token):
    """Имена видимых сетей; None — токен не действует (401/403)."""
    code, _, raw = api("GET", cfg["api_url"].rstrip("/") + "/network/v2.0/networks", token=token)
    if code in (401, 403):
        return None
    if not 200 <= code < 300:
        raise ToolError(f"Проверка токена не удалась (HTTP {code}).")
    try:
        return [str(network.get("name", "")) for network in json.loads(raw.decode("utf-8"))["networks"]]
    except (ValueError, KeyError, TypeError, AttributeError):
        raise ToolError("Проверка токена не удалась (неизвестный ответ API).") from None


def live_state(cfg, token):
    """'действует' / 'истёк или отозван' / список сетей при отказе по иной причине."""
    try:
        networks = list_networks(cfg, token)
    except ToolError as exc:
        return f"не проверен: {exc}"
    if networks is None:
        return "истёк или отозван"
    inside = [name for name in networks if name != cfg["exclude_network"]]
    return "действует" if inside else "действует, но проект не видит"


def local_time(moment):
    return moment.astimezone().strftime("%Y-%m-%d %H:%M")


def status(cfg, store, tell=print):
    if not store.exists():
        tell("Сохранённый токен: нет файла в хранилище дашборда.")
        return 1
    moment = datetime.datetime.fromtimestamp(store.TOKEN_PATH.stat().st_mtime, datetime.timezone.utc)
    age = (datetime.datetime.now(datetime.timezone.utc) - moment).total_seconds() / 3600
    tell(f"Сохранённый токен: файл хранилища от {local_time(moment)} ({age:.1f} ч назад, срок выпуска {cfg['lifetime_hours']} ч).")
    try:
        token = store.load()
    except store.TokenStoreError as exc:
        tell(f"Файл повреждён, прочитать не удалось: {exc}")
        return 1
    state = live_state(cfg, token)
    token = None
    tell(f"Проверка живым запросом к API: {state}.")
    return 0 if state == "действует" else 1


def set_user_env(name, value):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
    result = ctypes.c_ulong()
    ctypes.windll.user32.SendMessageTimeoutW(ctypes.c_void_p(0xFFFF), 0x1A, 0, "Environment", 2, 5000, ctypes.byref(result))


def issue(cfg, store, base, no_env=False, reset=False, ask_secret=ask_password, ask_line=input, tell=print):
    base.check()
    names = {key: f"{cfg['group']}/{title}" for key, title in ENTRIES.items()}
    if reset or any(base.get(names[key]) is None for key in CREDS):
        tell("\nНужны данные от личного кабинета облачного провайдера — те же четыре, что вводились")
        tell("в старом скрипте выпуска токена. Скрипт сохранит их в базу и больше спрашивать не будет.")
        tell("Пароль откроется отдельным окошком — вставь его туда клавишами Ctrl+V, затем Enter.")
        creds = {"login": ask_line("  1 из 4. Логин личного кабинета (обычно e-mail): ").strip(),
                 "account": ask_line("  2 из 4. Номер аккаунта (account_id): ").strip(),
                 "project": ask_line("  3 из 4. Имя проекта: ").strip(),
                 "password": (ask_secret("  4 из 4. Пароль личного кабинета (ввод не отображается): ") or "")}
        typed = creds["password"]
        creds["password"] = typed.strip()  # вставка тянет за собой пробел или перенос, а база хранит только одну строку
        if typed != creds["password"]:
            tell("Из пароля убраны лишние пробелы или перенос в начале/конце (так бывает при вставке из буфера).")
        empty = [title for key, title in (("login", "логин"), ("account", "номер аккаунта"), ("project", "имя проекта"), ("password", "пароль")) if not creds[key]]
        if empty:
            raise ToolError(f"Остались пустыми: {', '.join(empty)}. Каждое поле нужно набрать и нажать Enter. Запустите снова.")
        for key in CREDS:
            base.set(names[key], creds[key], notes=NOTES[key])
        tell("Доступ к панели сохранён в базе.")
    creds = {key: base.get(names[key]) for key in CREDS}

    tell("\nВыпускаю токен…")
    token, expires, variant = issue_token(cfg, creds)
    if variant:
        base.set(names["password"], creds["password"].strip(), notes=NOTES["password"])
        tell("В пароле были лишние пробелы или перенос в начале/конце — принят вариант без них, в базе он и сохранён.")
    creds = None
    base.hide(token)
    try:
        networks = list_networks(cfg, token)
    except ToolError:
        token = None
        raise
    if networks is None:
        token = None
        raise ToolError("Выданный токен API не принимает. Попробуйте ещё раз; повторится — разбираться с правами учётной записи.")
    if all(name == cfg["exclude_network"] for name in networks):
        token = None
        raise ToolError("Токен выпущен, но видит только внешнюю сеть, а не проект. Проверьте имя проекта и номер аккаунта (--reset-creds). Токен не сохранён.")

    store.save(token)
    tell("Токен проверен и записан в хранилище дашборда (зашифрован).")
    moment = datetime.datetime.now().astimezone()
    notes = f"Выпущен {moment:%Y-%m-%d %H:%M}" + (f", действует до {expires}" if expires else "")
    base.set(names["token"], token, notes=notes)
    tell(f"Выпуск записан в базу: {names['token']}" + (f", действует до {expires}" if expires else f", срок {cfg['lifetime_hours']} ч с момента выпуска"))

    if no_env:
        tell(f"Переменная окружения не менялась (--no-env).")
    else:
        set_user_env(cfg["env_name"], token)
        tell(f"Переменная окружения пользователя {cfg['env_name']} обновлена — она открытым текстом, см. памятку.")
    token = None


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):  # консоль Windows по умолчанию не UTF-8
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Временный токен облака: выпуск, проверка, шифрованное хранение")
    parser.add_argument("--status", action="store_true", help="показать состояние сохранённого токена, ничего не менять")
    parser.add_argument("--no-env", action="store_true", help="не записывать токен в переменную окружения пользователя")
    parser.add_argument("--reset-creds", action="store_true", help="заново спросить доступ к панели")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG), help="файл настроек (по умолчанию sc_token.local.json рядом со скриптом)")
    parser.add_argument("--db", default=DEFAULT_DB, help="путь к базе .kdbx")
    parser.add_argument("--cli", default=DEFAULT_CLI, help="путь к keepassxc-cli.exe")
    args = parser.parse_args(argv)
    try:
        cfg = load_config(args.config)
        store = load_store(cfg["store_dir"])
        if args.status:
            return status(cfg, store)
        print("ЧТО ЭТО. Выпуск временного токена (24 часа) для API облачного провайдера стенда.")
        print("Скрипт выпустит токен, проверит его и положит в зашифрованное хранилище дашборда.")
        print("Ничего не удаляет, облачные ресурсы не меняет; значения на экран не выводит.\n")
        print("Понадобится: 1) мастер-пароль базы KeePass;")
        print("2) если доступ ещё не сохранён — логин, номер аккаунта, имя проекта и пароль")
        print("личного кабинета (те же, что в старом скрипте выпуска токена).\n")
        base = Base(args.db, ask_password("Мастер-пароль базы KeePass (ввод не отображается): "), args.cli)
        issue(cfg, store, base, no_env=args.no_env, reset=args.reset_creds,
              ask_secret=ask_secret_box or getpass.getpass, ask_line=input)
        return 0
    except (ToolError, StoreError) as exc:
        print(f"\nОШИБКА: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
