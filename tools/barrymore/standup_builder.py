# -*- coding: utf-8 -*-
"""Builder стендапа штата Эво — Бэрримор собирает standup-data.json из ЖИВЫХ метрик,
а не из собственной памяти. Лекарство от «спящего Бэрримора»: стендап можно
генерировать по расписанию (план — 07:00), фактура собирается на месте.

Источники фактуры (каждый в try/except, недоступное = «н/д»):
  1. git              — uncommitted (M), untracked (??), последние 3 коммита
  2. orders-alerts    — Workspace/analytics/orders-alerts/YYYY-MM-DD.jsonl: счёт + последний
  3. леджер задач     — Memory/Engineering/Tasks/Active/*.json: counts по stage + свежие за 3 дня
  4. бриф             — первые 300 байт eVo/dashboard/brief.js → generatedAt
  5. дашборд          — http://127.0.0.1:8765/ (timeout 3)
  6. витрина          — URL из координат Workspace/private/vars/cloud-vm.json (timeout 5)
  7. техдолг-хвосты   — Workspace/private/resume/ и kwork-launch.md (rglob по private)

Запуск:
  py tools/barrymore/standup_builder.py               # dry-run: JSON на stdout, ничего не пишет
  py tools/barrymore/standup_builder.py --write       # записать eVo/dashboard/standup-data.json
  py tools/barrymore/standup_builder.py --write --out C:/Temp/test.json   # тестовая запись
  py tools/barrymore/standup_builder.py --dir C:/Work/Platform            # чужой корень

Без --write НИЧЕГО не перезаписывается. Внешних зависимостей нет: urllib вместо requests.
"""
import argparse
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

TZ_ESTATE = timezone(timedelta(hours=5))  # имение живёт в +05:00
ND = "н/д"

DASHBOARD_URL = "http://127.0.0.1:8765/"
RENT_DAY = (12, 4)  # аренда 04.12 (месяц, день) — 12-й месяц, 4-е число


def find_root():
    """Корень платформы: от __file__ (tools/barrymore/*.py → два уровня вверх)."""
    here = Path(__file__).resolve()
    root = here.parent.parent.parent
    if (root / "eVo" / "dashboard").is_dir() or (root / "Memory").is_dir():
        return root
    return Path.cwd()


def showcase_url():
    """Публичный URL витрины — из координат Workspace/private/vars/cloud-vm.json.
    Координаты в git не кладём (visibility rule / Docs/TEMPLATING.md);
    нет координат — проверка витрины тихо уходит в «н/д»."""
    try:
        cfg = json.loads((find_root() / "Workspace" / "private" / "vars" / "cloud-vm.json").read_text(encoding="utf-8"))
        ip = cfg.get("vm_public_ip")
        if ip:
            return f"http://{ip}/"
    except Exception:
        pass
    return None


def nd(value, default=ND):
    return default if value in (None, "") else str(value)


def collect_git(root):
    """git status --short + последние 3 коммита."""
    def git(args):
        r = subprocess.run(["git", "-C", str(root)] + args, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=20)
        return r.stdout

    status = git(["status", "--short"])
    modified = untracked = 0
    for line in status.splitlines():
        code = line[:2]
        if code.strip() == "??":
            untracked += 1
        elif code.strip():
            modified += 1
    commits = []
    raw = git(["log", "--format=%ad|%s", "-3", "--date=format:%d.%m %H:%M"])
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        when, _, subj = line.partition("|")
        commits.append({"date": when.strip(), "subject": subj.strip()})
    return {"ok": True, "modified": modified, "untracked": untracked, "commits": commits}


def collect_orders(root):
    """Сегодняшние алерты монитора заказов + последний улов."""
    today = datetime.now(TZ_ESTATE).strftime("%Y-%m-%d")
    path = root / "Workspace" / "analytics" / "orders-alerts" / f"{today}.jsonl"
    rows = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                rows.append(json.loads(line))
            except Exception:
                continue
    last = rows[-1] if rows else None
    return {"ok": True, "count": len(rows), "file": path.name, "last": last}


def collect_tasks(root):
    """Леджер задач: counts по stage + задачи, тронутые за последние 3 дня."""
    active = root / "Memory" / "Engineering" / "Tasks" / "Active"
    stages = {}
    fresh = []
    total = 0
    cutoff = datetime.now(timezone.utc) - timedelta(days=3)
    for p in sorted(active.glob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        total += 1
        stage = str(d.get("stage") or "?")
        stages[stage] = stages.get(stage, 0) + 1
        stamps = [d.get("createdAt")]
        for h in d.get("history") or []:
            stamps.append(h.get("at"))
        newest = None
        for s in stamps:
            if not s:
                continue
            try:
                dt = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                if newest is None or dt > newest:
                    newest = dt
            except ValueError:
                continue
        if newest is not None and newest >= cutoff:
            fresh.append({"id": str(d.get("id") or p.stem), "title": str(d.get("title") or "")[:70]})
    return {"ok": True, "total": total, "stages": stages, "fresh": fresh}


def collect_brief(root):
    """generatedAt из первых 300 байт brief.js."""
    p = root / "eVo" / "dashboard" / "brief.js"
    head = p.read_bytes()[:300].decode("utf-8", errors="replace")
    m = re.search(r'"generatedAt"\s*:\s*"([^"]+)"', head)
    return {"ok": True, "generatedAt": m.group(1) if m else None}


def http_code(url, timeout):
    """Код ответа или None (urllib вместо requests)."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return None


def collect_techdebt(root):
    """Хвосты: есть ли содержимое в Workspace/private/resume/ и где kwork-launch.md."""
    resume = root / "Workspace" / "private" / "resume"
    resume_has = False
    if resume.is_dir():
        resume_has = any(resume.iterdir())
    kwork = None
    private = root / "Workspace" / "private"
    if private.is_dir():
        for p in private.rglob("kwork-launch.md"):
            kwork = p
            break
    return {"ok": True, "resume": resume_has, "kwork_launch": str(kwork) if kwork else None}


def gather_facts(root):
    """Все источники; каждый обёрнут — падение одного не валит стендап."""
    def safe(name, fn):
        try:
            return fn(root)
        except Exception as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    facts = {
        "git": safe("git", collect_git),
        "orders": safe("orders", collect_orders),
        "tasks": safe("tasks", collect_tasks),
        "brief": safe("brief", collect_brief),
        "techdebt": safe("techdebt", collect_techdebt),
    }
    facts["dashboard_code"] = safe_call(lambda: http_code(DASHBOARD_URL, 3))
    facts["showcase_code"] = safe_call(lambda: http_code(showcase_url(), 5))
    return facts


def safe_call(fn):
    try:
        return fn()
    except Exception:
        return None


def days_to_rent():
    """Дней до аренды 04.12 (с переходом на следующий год, если дата прошла)."""
    today = date.today()
    month, day = RENT_DAY
    target = date(today.year, month, day)
    if target < today:
        target = date(today.year + 1, month, day)
    return (target - today).days


def plural_ru(n, one, few, many):
    """1 день / 2 дня / 5 дней — русская плюрализация."""
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return one
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return few
    return many


def last_alert_local(row):
    """Последний улов: (source, title, время в +05) — с запасными «н/д»."""
    if not row:
        return None, None, None
    source = nd(row.get("source"))
    title = nd(row.get("title"))
    when = row.get("ts")
    hhmm = None
    try:
        dt = datetime.fromisoformat(str(when).replace("Z", "+00:00"))
        hhmm = dt.astimezone(TZ_ESTATE).strftime("%H:%M")
    except Exception:
        hhmm = nd(when)
    return source, title, hhmm


def build_agents(facts):
    """Семёрка штата; в отчёты идут только реальные цифры из фактуры."""
    g = facts.get("git") or {}
    o = facts.get("orders") or {}
    t = facts.get("tasks") or {}
    b = facts.get("brief") or {}
    td = facts.get("techdebt") or {}
    dash = facts.get("dashboard_code")
    showcase = facts.get("showcase_code")
    rent = days_to_rent()
    rent_str = f"{rent} {plural_ru(rent, 'день', 'дня', 'дней')}"

    # --- Холмс: git / аномалии ---
    if g.get("ok"):
        commits = g.get("commits") or []
        last = commits[0] if commits else {}
        git_line = (f"Незакоммичено {g.get('modified', 0)} файлов, untracked {g.get('untracked', 0)} — "
                    f"спринт-контур по-прежнему живёт вне репозитория. "
                    f"Последний коммит {nd(last.get('date'))}: {nd(last.get('subject'))}.")
    else:
        git_line = f"git недоступен ({nd(g.get('error'))}) — работаю по памяти и это плохая примета."
    if td.get("ok"):
        tails = ("resume/ " + ("не пуст" if td.get("resume") else "отсутствует") +
                 ", kwork-launch.md " + ("на месте" if td.get("kwork_launch") else "не найден"))
    else:
        tails = ND
    holmes = {
        "id": "holmes", "name": "Холмс", "emoji": "🕵️", "role": "Ревизор платформы", "state": "done",
        "report": f"Джентльмены, дедукция по рабочему дереву. {git_line} "
                  f"Техдолг-хвосты: {tails}. Аномалий сверх этого не вижу — пока тихо.",
        "numbers": [
            {"label": "Незакоммичено", "value": nd(g.get("modified"), ND) + " файлов" if g.get("ok") else ND},
            {"label": "Untracked", "value": nd(g.get("untracked")) if g.get("ok") else ND},
            {"label": "Хвосты техдолга", "value": tails},
        ],
        "next": "План коммита спринт-файлов одним пакетом — после первого чека; куки Kwork держать вне git.",
    }

    # --- Рокфеллер: каналы денег / аренда 04.12 ---
    orders_count = o.get("count") if o.get("ok") else None
    rockefeller = {
        "id": "rockefeller", "name": "Рокфеллер", "emoji": "📊", "role": "Финансовый советник", "state": "done",
        "report": f"Капитал ждёт каналов, каналы дежурят. "
                  f"Монитор заказов за сегодня поймал {nd(orders_count, '0')} алертов — канал подачи жив. "
                  f"До аренды 04.12 осталось {rent_str} — подушка не бесконечна. "
                  f"Пакет запуска Kwork {'на месте, ждёт рук Sovereign' if td.get('kwork_launch') else 'на диске не найден — проверить'}.",
        "numbers": [
            {"label": "До аренды 04.12", "value": rent_str},
            {"label": "Канал подачи", "value": f"{nd(orders_count, ND)} алертов сегодня" if o.get("ok") else ND},
            {"label": "Пакет Kwork", "value": "kwork-launch.md на месте" if td.get("kwork_launch") else "не найден"},
        ],
        "next": "Руки Sovereign: профиль + выкладка кворков; Payoneer UZ — гейт выплат.",
    }

    # --- Хантер: монитор / заказы / алерты ---
    if o.get("ok") and o.get("last"):
        src, title, hhmm = last_alert_local(o["last"])
        hunt_line = (f"Дежурство в штатном режиме: за сегодня {o.get('count', 0)} алертов в JSONL. "
                     f"Последний улов — «{title}» ({src}, {hhmm} по имению).")
    elif o.get("ok"):
        hunt_line = "Дежурство в штатном режиме, но за сегодня алертов нет — канал молчит."
    else:
        hunt_line = f"Алерты недоступны ({nd(o.get('error'))}) — проверить монитор."
    hunter = {
        "id": "hunter", "name": "Хантер", "emoji": "🎯", "role": "Охотник за заказами", "state": "done",
        "report": f"{hunt_line} Слежу за живыми тремя TG-каналами и fl.ru, каждые 20 минут; мёртвые вычищены. "
                  f"Отклик в первые 10–15 минут решает.",
        "numbers": [
            {"label": "Алерты сегодня", "value": nd(o.get("count")) if o.get("ok") else ND},
            {"label": "Последний улов", "value": (f"{src}, {hhmm}" if o.get("ok") and o.get("last") else ND)},
            {"label": "Монитор", "value": "fl.ru + 3 живых TG (4 мёртвых вычищены)"},
        ],
        "next": "Отклики на Бирже запросов Kwork в первые 10–15 минут; куки Kwork → источник в монитор.",
    }

    # --- Ватсон: полигон (ВМ — статус-строка, ssh не тянем) ---
    watson = {
        "id": "watson", "name": "Ватсон", "emoji": "🧪", "role": "Офицер полигона Kali", "state": "done",
        "report": "Полигоны в строю. Активный полигон — облачная ВМ: Vulhub, консоль атак на борту, "
                  "журнал циклов — E-059. Локальный Kali спит бережно — исходники живы, мощности отданы денежному спринту. "
                  "Раунды возобновим по свистку.",
        "numbers": [
            {"label": "Активный полигон", "value": "ВМ: см. E-059"},
            {"label": "Локальный Kali", "value": "спит (бережно)"},
            {"label": "ssh-проверка", "value": "не выполнялась (по регламенту)"},
        ],
        "next": "Раунды red-blue по свистку — полигон и консоль готовы.",
    }

    # --- Соломон: ценность / приоритеты (леджер задач) ---
    if t.get("ok"):
        stages = t.get("stages") or {}
        stage_line = ", ".join(f"{k} {v}" for k, v in sorted(stages.items())) or "пусто"
        fresh_n = len(t.get("fresh") or [])
        fresh_line = (f"За три дня затронуто {fresh_n} {plural_ru(fresh_n, 'задача', 'задачи', 'задач')} — "
                      f"конвейер не зарастает паутиной."
                      if fresh_n else
                      "За три дня свежих задач не заводилось — либо тихо, либо конвейер простаивает.")
    else:
        stage_line, fresh_n = ND, None
    solomon = {
        "id": "solomon", "name": "Соломон", "emoji": "🧙", "role": "Верховный советник по ценности", "state": "done",
        "report": f"О ценности. В Active {nd(t.get('total'))} задач: {stage_line}. {fresh_line} "
                  f"Приоритет недели прежний: деньги важнее полировки.",
        "numbers": [
            {"label": "Задач Active", "value": nd(t.get("total")) if t.get("ok") else ND},
            {"label": "stage todo", "value": str((t.get("stages") or {}).get("todo")) if t.get("ok") else ND},
            {"label": "Свежих за 3 дня", "value": str(fresh_n) if fresh_n is not None else ND},
        ],
        "next": "Разгрести todo-хвост канбана, не трогая денежный спринт.",
    }

    # --- Бендер: касса / цель недели ---
    bender = {
        "id": "bender", "name": "Бендер", "emoji": "🤖", "role": "Владелец внутренней кассы", "state": "done",
        "report": f"Касса пока пуста, но смета смехотворно конкретна. Записей прихода в леджере: {ND} — "
                  f"касса ещё не подключена источником к сборщику (подключу, как появится активный леджер). "
                  f"До аренды {rent_str}, цель недели прежняя — первый чек с кворка. "
                  f"Империя будет при деньгах, вопрос — в какой четверг.",
        "numbers": [
            {"label": "Приход", "value": ND},
            {"label": "До аренды 04.12", "value": rent_str},
            {"label": "Цель недели", "value": "первый чек с кворка"},
        ],
        "next": "Первый чек → первая реальная запись прихода в леджер.",
    }

    # --- Сторож: серверы / бриф / расписания ---
    ok_servers = (1 if dash == 200 else 0) + (1 if showcase == 200 else 0)
    steward = {
        "id": "steward", "name": "Сторож", "emoji": "🚨", "role": "Автодиагностика дома", "state": "done",
        "report": f"Диагностика дома. Дашборд {'жив — HTTP ' + str(dash) if dash else 'не отвечает (' + ND + ')'}; "
                  f"витрина {'жива — HTTP ' + str(showcase) if showcase else 'не отвечает (' + ND + ')'}. "
                  f"Бриф сгенерирован {nd(b.get('generatedAt'))}. "
                  f"Этот стендап собран builder'ом из живых метрик — осталось поставить его в расписание 07:00, поводок на мне.",
        "numbers": [
            {"label": "серверы", "value": f"{ok_servers}/2 (дашборд + витрина)"},
            {"label": "бриф", "value": nd(b.get("generatedAt"))},
            {"label": "стендап", "value": "builder из метрик (пробуждение Бэрримора)"},
        ],
        "next": "Поставить builder стендапа в расписание 07:00 — ждёт слова Sovereign (поводок).",
    }

    return [holmes, rockefeller, hunter, watson, solomon, bender, steward]


def build_standup(root):
    facts = gather_facts(root)
    now = datetime.now(TZ_ESTATE)
    rent = days_to_rent()
    rent_str = f"{rent} {plural_ru(rent, 'день', 'дня', 'дней')}"
    g = facts.get("git") or {}
    o = facts.get("orders") or {}
    t = facts.get("tasks") or {}
    dash = facts.get("dashboard_code")
    showcase = facts.get("showcase_code")
    b = facts.get("brief") or {}

    agents = build_agents(facts)
    open_speech = ("Добрая ночь, руководитель проекта. Штат в сборе, зал открыт, регламент прежний — "
                   "две минуты на доклад: чем жили, что цифры показывают, что дальше. "
                   f"Сегодня докладывает builder: фактура собрана из живых метрик на "
                   f"{now.strftime('%d.%m %H:%M')}, а не из памяти Бэрримора. Прошу всех по существу.")
    close_speech = (
        f"Собрание закрыто, руководитель проекта. Семь докладов, одна мелодия. Фактура на "
        f"{now.strftime('%d.%m')}: незакоммичено {nd(g.get('modified'), ND)}, untracked {nd(g.get('untracked'), ND)}, "
        f"алертов за день {nd(o.get('count'), ND)}, задач в Active {nd(t.get('total'), ND)}, "
        f"дашборд HTTP {dash if dash else ND}, витрина HTTP {showcase if showcase else ND}, бриф {nd(b.get('generatedAt'), ND)}. "
        f"До аренды 04.12 — {rent_str}, цель недели — первый чек. Доброй ночи.")

    data = {
        "meta": {
            "opened_at": now.isoformat(timespec="seconds"),
            "chair": "Бэрримор",
            "phase": "closed",
            "title": "Стоячий стендап штата Эво",
        },
        "chair_speech": {
            "open": open_speech,
            "current": "Заседание закрыто.",
            "close": close_speech,
        },
        "agents": agents,
    }
    diag = {
        "git": g.get("ok"), "orders": o.get("ok"), "tasks": t.get("ok"),
        "brief": b.get("ok"), "dashboard": dash, "showcase": showcase,
    }
    return data, diag


def main():
    ap = argparse.ArgumentParser(description="Builder стендапа штата Эво (Бэрримор из живых метрик)")
    ap.add_argument("--write", action="store_true",
                    help="записать standup-data.json (без флага — dry-run: JSON на stdout, ничего не пишется)")
    ap.add_argument("--dir", default=None, help="корень платформы (по умолчанию — вычисляется от __file__)")
    ap.add_argument("--out", default=None,
                    help="путь записи при --write (по умолчанию eVo/dashboard/standup-data.json; для тестов)")
    args = ap.parse_args()

    root = Path(args.dir).resolve() if args.dir else find_root()
    data, diag = build_standup(root)

    print(f"фактура: git={'ok' if diag['git'] else 'НЕТ'} orders={diag['orders']} tasks={diag['tasks']} "
          f"brief={diag['brief']} | дашборд={diag['dashboard']} витрина={diag['showcase']}", file=sys.stderr)

    payload = json.dumps(data, ensure_ascii=False, indent=1) + "\n"
    if not args.write:
        # dry-run: ничего не перезаписываем
        sys.stdout.write(payload)
        return

    out = Path(args.out) if args.out else root / "eVo" / "dashboard" / "standup-data.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        f.write(payload)
    print(f"записано: {out} ({len(payload)} байт)", file=sys.stderr)


if __name__ == "__main__":
    main()
