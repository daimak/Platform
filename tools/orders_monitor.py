# -*- coding: utf-8 -*-
"""Монитор живых ЗАКАЗОВ с бирж фриланса — алерт по свежим (парсинг/боты/автоматизация/DevOps).

Отличие от job_search.py: там вакансии и общий фриланс, здесь только заказы, которые
можно взять в работу сегодня, с фильтром по свежести (скорость отклика решает).

Источники v1 (анонимно, без аккаунтов):
  fl.ru        — лента /projects/ (гостю видна часть заказов)
  t.me/s/<кан> — веб-превью Telegram-каналов заказов (без API)
  kwork        — лента проектов отдаётся только под логином; добавим источником с куками,
                 когда будет аккаунт (см. заметку в хвосте файла)

Выдача: консоль + JSONL-алерт Workspace/analytics/orders-alerts/YYYY-MM-DD.jsonl
(дедуп по URL внутри дня). Опционально пуш в Telegram-бота (--tg-token/--tg-chat).

Запуск:
  py tools/orders_monitor.py                    # разовый прогон (алерт: заказы младше 90 мин)
  py tools/orders_monitor.py --loop 15          # дежурство: проверка каждые 15 минут
  py tools/orders_monitor.py --max-age-min 30 --tg-token XXX --tg-chat 123456
"""
import argparse
import json
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import job_search as js  # переиспользуем UA, fetch_flru, fetch_telegram, каналы

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# Ключевые слова ЗАКАЗОВ (то, что мы готовы делать в 24-48 ч). Расширяй свободно.
ORDER_KEYWORDS = [
    "парс", "скрап", "scraper", "scraping", "spider", "краул", "crawl",
    "бот", "bot", "автоматизац", "автоматизир", "автоматиз",
    "сбор данных", "выгрузк", "таблиц", "excel", "гугл-таблиц",
    "эмуляц", "накрутк", "регистрац аккаунт",
    "devops", "sre", "настройк сервер", "деплой", "docker", "kubernetes",
    "python", "скрипт", "api интеграц", "интеграц api", "интеграц с api",
    # security-lane (21.11): аудит/hardening — витрина security
    "аудит безопас", "безопасност", "pentest", "пентест", "pen test",
    "уязвимост", "vulnerab", "xss", "sql-инъекц", "sql inject",
    "ddos", "hardening", "закрыть дыр", "защита сайт", "защита сервер",
]

# Каналы заказов/найма. Проверка живости 21.11.2026 (лейны A/B охоты):
# мертвы @freelance_orders/@kwork_orders (2023), @devops_vacancies (09.2025),
# @jobs_in_uzbekistan (2024). Живы три ниже — посты за последние 1-2 дня.
ORDER_TG_CHANNELS = [
    "remote_jobs_ru",
    "uzdev_jobs",
    "jc_it",
]

ALERT_DIR = ROOT / "Workspace" / "analytics" / "orders-alerts"

_REL_TIME = re.compile(r"(\d+)\s*(сек|мин|час|дн)", re.I)
# «22 минуты назад», «5 мин. назад», «только что» — текст времени в карточке FL.ru
_BACK_RE = re.compile(r"(только что|\d+\s*(?:секунд|сек\.?|минут|мин\.?|час[а-я]*|час\.?)[^\s<]*\s*назад)", re.I)
_TODAY_RE = re.compile(r"сегодня\s+(\d{1,2}):(\d{2})", re.I)


def fetch_flru_orders():
    """Заказы FL.ru с временем публикации («N минут назад») и текстом для фильтра.

    Своя функция вместо job_search.fetch_flru: там date="" и без сниппета,
    а для алерта свежести нужны оба.
    """
    r = requests.get("https://www.fl.ru/projects/",
                     headers={**js.UA, "Accept-Language": "ru,en;q=0.9"}, timeout=15)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    out = []
    for card in soup.select('div.b-post[id^="project-item"]'):
        a = card.select_one("h2 a, .b-post__title a")
        if not a or not a.get("href"):
            continue
        when_el = card.find(string=_BACK_RE)
        when = when_el.strip() if when_el else ""
        body_el = card.select_one(".b-post__txt, .b-post__description")
        body = body_el.get_text(" ", strip=True) if body_el else ""
        if not body:
            body = card.get_text(" ", strip=True)[:300]
        href = a["href"]
        out.append({
            "source": "FL.ru",
            "title": a.get_text(" ", strip=True),
            "company": "fl.ru",
            "location": "",
            "salary": "",
            "date": when,
            "url": "https://www.fl.ru" + href if href.startswith("/") else href,
            "snippet": body[:250],
        })
    return out


def safe(name, fn):
    try:
        return fn()
    except Exception as e:
        print(f"  [skip] {name}: {e}")
        return []


def age_minutes(item):
    """Возраст заказа в минутах или None, если время не распознано."""
    d = (item.get("date") or "").strip()
    if not d:
        return None
    try:
        dt = datetime.fromisoformat(d.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - dt).total_seconds() / 60
    except ValueError:
        pass
    m = _TODAY_RE.search(d)
    if m:  # «сегодня 12:34» — локальное время публикации
        now = datetime.now()
        pub = now.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0)
        return (now - pub).total_seconds() / 60
    m = _REL_TIME.search(d)
    if m:
        n, unit = int(m.group(1)), m.group(2).lower()
        return n * {"сек": 1 / 60, "мин": 1, "час": 60, "дн": 1440}[unit]
    if re.search(r"только что|now|сейчас", d, re.I):
        return 0
    return None


_ORDER_RES = []
for _kw in ORDER_KEYWORDS:
    # «бот»/«bot» только с границы слова: иначе матчится в «подработка»/«разработать»
    _ORDER_RES.append(re.compile(rf"\b{_kw}" if _kw in ("бот", "bot") else re.escape(_kw), re.I))


def matches_order(item):
    text = f"{item.get('title','')} {item.get('snippet','')}"
    return any(rx.search(text) for rx in _ORDER_RES)


def collect(channels):
    items = safe("fl.ru", fetch_flru_orders)
    for ch in channels:
        items += safe(f"tg @{ch}", lambda c=ch: js.fetch_telegram(c))
        time.sleep(0.4)
    return items


def filter_fresh(items, max_age_min):
    out, unknown = [], []
    for it in items:
        if not matches_order(it):
            continue
        age = age_minutes(it)
        if age is None:
            unknown.append(it)
        elif age <= max_age_min:
            it["_age_min"] = int(age)
            out.append(it)
    out.sort(key=lambda x: x.get("_age_min", 9999))
    return out, unknown


def load_seen(alert_file):
    if not alert_file.exists():
        return set()
    seen = set()
    for line in alert_file.read_text(encoding="utf-8").splitlines():
        try:
            seen.add(json.loads(line).get("url"))
        except Exception:
            continue
    return seen


def write_alerts(fresh, alert_file):
    alert_file.parent.mkdir(parents=True, exist_ok=True)
    seen = load_seen(alert_file)
    rows = []
    for it in fresh:
        if it.get("url") in seen:
            continue
        rows.append({
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "source": it.get("source"),
            "title": it.get("title"),
            "url": it.get("url"),
            "salary": it.get("salary", ""),
            "age_min": it.get("_age_min"),
            "snippet": (it.get("snippet") or "")[:200],
        })
    if rows:
        with alert_file.open("a", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return rows


def tg_notify(rows, token, chat):
    if not rows or not token or not chat:
        return
    lines = [f"🔥 {r['source']}: {r['title'][:80]}\n{r['url']}" for r in rows[:8]]
    text = "Новые заказы:\n\n" + "\n\n".join(lines)
    try:
        r = requests.get(
            f"https://api.telegram.org/bot{token}/sendMessage",
            params={"chat_id": chat, "text": text[:4000], "disable_web_page_preview": "false"},
            timeout=10,
        )
        if r.status_code != 200:
            # тело ответа TG ошибку описывает, токен в URL не печатаем (секрет)
            print(f"  [warn] TG-пуш не принят: HTTP {r.status_code}: {r.text[:200]}")
    except Exception as e:
        # requests включает URL с токеном в текст исключения — редачим
        print(f"  [warn] TG-пуш не ушёл: {type(e).__name__}: {str(e).replace(str(token), '***')}")


def run_once(max_age_min, channels, tg_token=None, tg_chat=None, quiet_seen=False):
    today = datetime.now().strftime("%Y-%m-%d")
    alert_file = ALERT_DIR / f"{today}.jsonl"
    print(f"— сбор заказов ({datetime.now().strftime('%H:%M:%S')}) —")
    items = collect(channels)
    fresh, unknown = filter_fresh(items, max_age_min)
    rows = write_alerts(fresh, alert_file)
    tg_notify(rows, tg_token, tg_chat)
    shown = 0
    for it in fresh:
        already = it.get("url") not in {r["url"] for r in rows}
        if quiet_seen and already:
            continue
        shown += 1
        age = f"{it.get('_age_min')} мин" if it.get("_age_min") is not None else "возраст ?"
        print(f"[{age:>9}] {it.get('source','')}: {it.get('title','')[:90]}")
        print(f"            {it.get('url','')}")
        snip = (it.get("snippet") or "").replace("\n", " ")[:140]
        if snip:
            print(f"            {snip}")
    if unknown and not quiet_seen:
        print(f"— без распознанного времени ({len(unknown)}), посмотри руками: —")
        for it in unknown[:6]:
            print(f"  [возраст ?] {it.get('source','')}: {it.get('title','')[:90]}")
            print(f"              {it.get('url','')}")
    print(f"итого: свежих {len(fresh)}, новых алертов {len(rows)} → {alert_file.name}")
    return fresh, rows


def main():
    ap = argparse.ArgumentParser(description="Монитор свежих заказов (fl.ru + Telegram)")
    ap.add_argument("--loop", type=int, default=0, metavar="MIN",
                    help="дежурить: повторять каждые MIN минут")
    ap.add_argument("--max-age-min", type=int, default=90,
                    help="свежесть заказа для алерта (минут, по умолчанию 90)")
    ap.add_argument("--tg-token", default=None, help="токен Telegram-бота для пуша")
    ap.add_argument("--tg-chat", default=None, help="chat_id для пуша")
    ap.add_argument("--channels", default=",".join(ORDER_TG_CHANNELS),
                    help="t.me-каналы через запятую (без @)")
    args = ap.parse_args()
    channels = [c.strip().lstrip("@") for c in args.channels.split(",") if c.strip()]

    if args.loop:
        while True:
            # разовый сбой (занятый файл, упавшая запись) не должен убивать дежурство
            try:
                run_once(args.max_age_min, channels, args.tg_token, args.tg_chat, quiet_seen=True)
            except Exception as e:
                print(f"  [warn] прогон упал, дежурство продолжается: {type(e).__name__}: {e}")
            print(f"— сплю {args.loop} мин —")
            time.sleep(args.loop * 60)
    else:
        run_once(args.max_age_min, channels, args.tg_token, args.tg_chat)


if __name__ == "__main__":
    main()
