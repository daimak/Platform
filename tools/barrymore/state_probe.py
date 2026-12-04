#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Barrymore state probe — детерминированный срез «что с домом прямо сейчас».

Зачем: утренний бриф (morning-brief-agent.py) отдавал LLM фиксированный набор
текстов и получал пересказ. Здесь — ФАКТЫ, добытые кодом: git, версии в
документах, живость сервисов, возраст отчётов, очередь заданий Бэрримору,
согласованность штата и реестра. Оркестратор (skill barrymore) опирается на этот
JSON и не выдумывает цифры.

Свойства (ADR-003/004/005):
- только чтение; единственный «выход» — stdout (или --out файл по явной просьбе);
- только stdlib; секреты не читает: Workspace/.env, Workspace/private, intel,
  pentest не открываются и не перечисляются;
- сеть — только TCP-connect к 127.0.0.1 (без запросов, без данных);
- git — только status/rev-list/log/branch (без fetch, если нет --fetch).

Запуск:
  python tools/barrymore/state_probe.py            # JSON
  python tools/barrymore/state_probe.py --md       # человекочитаемо
  python tools/barrymore/state_probe.py --fetch    # перед замером сделать git fetch
  python tools/barrymore/state_probe.py --delta    # что изменилось с прошлого --snapshot
  python tools/barrymore/state_probe.py --snapshot # запомнить срез (после выдачи доклада)
"""

import argparse
import json
import re
import socket
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TASHKENT = timezone(timedelta(hours=5), "Tashkent")
NOW = datetime.now(TASHKENT)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# Автогенерируемые файлы: их «грязь» не считается правкой человека/агента.
GENERATED = ("eVo/dashboard/brief.js", "eVo/dashboard/hunter-report.js",
             "eVo/dashboard/orders-triage.js", "eVo/dashboard/vacancies.js",
             "eVo/dashboard/standup-data.json")
SERVICES = {
    "dashboard": 8765,        # tools/barrymore/dashboard-server.py
    "llm_gateway": 31415,     # FreeLLMAPI-шлюз (резерв)
    "rl_console": 8788,       # консоль полигонов
    "evofind": 8973,          # быстрый поиск по репо
}


def sh(*args: str, timeout: int = 20, lstrip_keep: bool = False) -> str:
    try:
        r = subprocess.run(args, cwd=ROOT, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
        out = r.stdout
        return out.rstrip() if lstrip_keep else out.strip()
    except Exception as e:  # noqa: BLE001
        return f"ERR: {e}"


def read(rel: str) -> str:
    p = ROOT / rel
    return p.read_text(encoding="utf-8-sig", errors="replace") if p.exists() else ""


def days_ago(d: datetime) -> float:
    return max(0.0, round((NOW - d.astimezone(TASHKENT)).total_seconds() / 86400, 1))


def parse_date(s: str):
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s or "")
    if not m:
        return None
    try:
        return datetime(int(m[1]), int(m[2]), int(m[3]), tzinfo=TASHKENT)
    except ValueError:  # невалидная дата вроде 2026-02-30 не должна ронять срез
        return None


# ───────────────────────── git ─────────────────────────
def probe_git() -> dict:
    out = {"branch": sh("git", "branch", "--show-current"),
           "head": sh("git", "log", "-1", "--format=%h %ad %s", "--date=short")[:160]}
    ab = sh("git", "rev-list", "--left-right", "--count", "HEAD...@{u}")
    if ab and not ab.startswith("ERR") and "\t" in ab:
        ahead, behind = ab.split("\t")
        out["ahead"], out["behind"] = int(ahead), int(behind)
    else:
        out["ahead"] = out["behind"] = None
    porcelain = sh("git", "status", "--porcelain=v1", "-uall", lstrip_keep=True).splitlines()
    groups, generated, deleted, untracked = {}, 0, 0, 0
    for line in porcelain:
        code, path = line[:2], line[3:].strip().strip('"')
        if " -> " in path:
            path = path.split(" -> ")[-1]
        if path in GENERATED:
            generated += 1
            continue
        top = "/".join(path.split("/")[:2]) if "/" in path else path
        groups[top] = groups.get(top, 0) + 1
        if "D" in code:
            deleted += 1
        if code == "??":
            untracked += 1
    out["dirty_total"] = len(porcelain)
    out["dirty_generated"] = generated
    out["dirty_human"] = len(porcelain) - generated
    out["deleted"] = deleted
    out["untracked"] = untracked
    out["dirty_by_area"] = dict(sorted(groups.items(), key=lambda kv: -kv[1])[:12])
    last = sh("git", "log", "-1", "--format=%aI")
    try:
        out["last_commit_days_ago"] = days_ago(datetime.fromisoformat(last))
    except Exception:  # noqa: BLE001
        out["last_commit_days_ago"] = None
    rel = sh("git", "branch", "-r", "--list", "origin/release/*").split()
    out["release_branches"] = [b.replace("origin/", "") for b in rel]
    return out


# ──────────────────── версии и свежесть документов ────────────────────
def probe_docs() -> dict:
    version = read("VERSION").strip()
    checks = []

    def add(name, found, ok_hint=None):
        stale = (found is not None) and (version not in str(found))
        checks.append({"doc": name, "says": found, "stale_vs_VERSION": stale if found else None})

    m = re.search(r"Текущая версия:\s*\**\s*([\d.]+)", read("README.md"))
    add("README.md", m[1] if m else None)
    m = re.search(r"`VERSION`\s*=\s*([\d.]+)", read("Docs/Map.md"))
    add("Docs/Map.md", m[1] if m else None)
    m = re.search(r"\(([\d.]+)\)", read(".github/copilot-instructions.md")[:600])
    add(".github/copilot-instructions.md", m[1] if m else None)
    m = re.search(r"`VERSION`\s*=\s*([\d.]+)", read("Memory/Engineering/STATE.md"))
    add("Memory/Engineering/STATE.md", m[1] if m else None)

    dated = {}
    cur = read("Memory/Context/CURRENT.md")
    m = re.search(r"Date:\s*(\S+)", cur)
    dated["Memory/Context/CURRENT.md"] = m[1] if m else None
    m = re.search(r"Обновлено:\s*(\d{4}-\d{2}-\d{2})", read("Memory/Engineering/STATE.md"))
    dated["Memory/Engineering/STATE.md"] = m[1] if m else None
    log = read("Memory/Engineering/LOG.md")
    ids = re.findall(r"^## (E-\d+) \| (\d{4}-\d{2}-\d{2})", log, re.M)
    dated["Memory/Engineering/LOG.md (tail %s)" % (ids[-1][0] if ids else "?")] = ids[-1][1] if ids else None
    cl = re.findall(r"^(\d{4}-\d{2}-\d{2})\s*\|", read("CHANGELOG.md"), re.M)
    dated["CHANGELOG.md (tail)"] = cl[-1] if cl else None
    ages = {}
    for k, v in dated.items():
        d = parse_date(v)
        ages[k] = {"date": v, "days_old": days_ago(d) if d else None}
    return {"VERSION": version, "version_mentions": checks, "dated_docs": ages}


# ─────────────────────────── сервисы ───────────────────────────
def probe_services() -> dict:
    res = {}
    for name, port in SERVICES.items():
        s = socket.socket()
        s.settimeout(0.6)
        try:
            s.connect(("127.0.0.1", port))
            res[name] = {"port": port, "up": True}
        except Exception:  # noqa: BLE001
            res[name] = {"port": port, "up": False}
        finally:
            s.close()
    t = sh("powershell", "-NoProfile", "-Command",
           "Get-ScheduledTask | Where-Object {$_.TaskName -match 'Barrymore|Platform|Evo|Vitrina'} "
           "| ForEach-Object { $_.TaskName + '=' + $_.State }", timeout=25)
    res["scheduled_tasks"] = [x for x in t.splitlines() if x and not x.startswith("ERR")]
    return res


# ─────────────────────────── задачи ───────────────────────────
def probe_tasks() -> dict:
    active, by_prio = [], {}
    for p in sorted((ROOT / "Memory/Engineering/Tasks/Active").glob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8-sig"))
        except Exception:  # noqa: BLE001
            active.append({"id": p.stem, "error": "не разбирается JSON"})
            continue
        created = d.get("createdAt")
        age = None
        try:
            age = days_ago(datetime.fromisoformat(created.replace("Z", "+00:00")))
        except Exception:  # noqa: BLE001
            pass
        prio = d.get("priority", "?")
        by_prio[prio] = by_prio.get(prio, 0) + 1
        active.append({"id": d.get("id", p.stem), "title": str(d.get("title", ""))[:90],
                       "priority": prio, "status": d.get("status"), "stage": d.get("stage"),
                       "age_days": age})
    urgent = [t for t in active if t.get("priority") == "urgent"]
    old = sorted([t for t in active if (t.get("age_days") or 0) > 14],
                 key=lambda t: -(t["age_days"] or 0))
    return {"active_total": len(active), "by_priority": by_prio,
            "urgent": urgent, "oldest": old[:8]}


def probe_inbox() -> list:
    """Задания Бэрримору: Memory/Barrymore/TASK-*.md (протокол TASK-PROTOCOL.md)."""
    items = []
    for p in sorted((ROOT / "Memory/Barrymore").glob("TASK-*.md")):
        txt = p.read_text(encoding="utf-8-sig", errors="replace")
        status = re.search(r"\*\*Статус:\*\*\s*([^\n]+)", txt)
        title = txt.splitlines()[0].lstrip("# ").strip() if txt else p.name
        items.append({"file": f"Memory/Barrymore/{p.name}", "title": title[:120],
                      "status": status[1].strip() if status else "не указан",
                      "done_marker": "ВЫПОЛНЕНО" in txt.upper()})
    return items


# ─────────────────────────── отчёты ───────────────────────────
def probe_reports() -> dict:
    latest = {}
    for p in (ROOT / "Memory/Engineering/Reports").glob("Report-*.md"):
        m = re.match(r"Report-(\d{4}-\d{2}-\d{2})-(.+)\.md", p.name)
        if not m:
            continue
        kind = m[2]
        if kind not in latest or m[1] > latest[kind]["date"]:
            latest[kind] = {"date": m[1], "file": p.name}
    for k, v in latest.items():
        v["days_old"] = days_ago(parse_date(v["date"]))
    brief = read("eVo/dashboard/brief.js")
    m = re.search(r'"generatedAt":\s*"([^"]+)"', brief)
    latest["_morning_brief"] = {"generatedAt": m[1] if m else None,
                                "llm_error": '"error": "LLM' in brief}
    return latest


# ───────────────────── штат vs реестр vs паспорта ─────────────────────
def probe_fleet() -> dict:
    out = {}
    try:
        staff = json.loads(read("Memory/Agents/estate-staff.json"))
        reg = json.loads(read("tools/agents/registry.json"))
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}
    members = staff.get("members", []) + staff.get("guests", [])
    passports = {p.stem.lower() for p in (ROOT / "Memory/Agents").glob("*.md")}
    reg_agents = {k.lower() for k in reg.get("agents", {})}
    claude_agents = {p.stem.lower() for p in (ROOT / ".claude/agents").glob("*.md")} \
        if (ROOT / ".claude/agents").exists() else set()
    rows, no_passport, runtime_listed_not_in_registry = [], [], []
    for m in members:
        name_l = str(m.get("name", "")).lower()
        has_pass = bool(m.get("passport")) and (ROOT / m["passport"]).exists() \
            if m.get("passport") else False
        rt = m.get("runtime")
        rows.append({"id": m.get("id"), "name": m.get("name"), "status": m.get("status"),
                     "rank": m.get("rank"), "runtime": bool(rt),
                     "native_agent": (Path(m["passport"]).stem.lower() if m.get("passport") else m.get("id", "").lower()) in claude_agents})
        if m.get("passport") and not has_pass:
            no_passport.append(m.get("id"))
        if rt and "run_agent.py" in str(rt):
            a = re.search(r"--agent\s+(\w+)", str(rt))
            if a and a[1].lower() not in reg_agents:
                runtime_listed_not_in_registry.append(m.get("id"))
    out["staff_version"] = staff.get("version")
    out["staff_updated"] = staff.get("updated")
    out["members_total"] = len(members)
    out["with_runtime"] = sum(1 for r in rows if r["runtime"])
    out["native_agents"] = sorted(claude_agents)
    out["registry_agents"] = sorted(reg.get("agents", {}).keys())
    out["no_passport_file"] = no_passport
    out["runtime_claimed_but_not_in_registry"] = runtime_listed_not_in_registry
    out["roster"] = rows
    return out


def build() -> dict:
    return {"generated_at": NOW.strftime("%Y-%m-%d %H:%M (Tashkent)"),
            "git": probe_git(), "docs": probe_docs(), "services": probe_services(),
            "tasks": probe_tasks(), "barrymore_inbox": probe_inbox(),
            "reports": probe_reports(), "fleet": probe_fleet()}


def render_md(d: dict) -> str:
    g, docs, sv, tk, fl = d["git"], d["docs"], d["services"], d["tasks"], d["fleet"]
    L = [f"# Срез состояния · {d['generated_at']}", ""]
    L += [f"**Git:** ветка `{g['branch']}`, HEAD {g['head']}",
          f"- отставание от origin: ahead {g['ahead']} / behind {g['behind']}; "
          f"грязь: {g['dirty_human']} файлов (+{g['dirty_generated']} автогенерируемых); "
          f"удалено {g['deleted']}, новых {g['untracked']}; последний коммит {g['last_commit_days_ago']} дн. назад",
          f"- зоны правок: {g['dirty_by_area']}", ""]
    L += [f"**Версия:** VERSION = {docs['VERSION']}"]
    for c in docs["version_mentions"]:
        if c["stale_vs_VERSION"]:
            L.append(f"- ⚠ {c['doc']} говорит {c['says']}")
    for k, v in docs["dated_docs"].items():
        if (v["days_old"] or 0) > 7:
            L.append(f"- ⚠ {k}: {v['date']} ({v['days_old']} дн.)")
    L.append("")
    L.append("**Сервисы:** " + ", ".join(f"{k}:{'UP' if v['up'] else 'DOWN'}" for k, v in sv.items()
                                         if isinstance(v, dict) and 'up' in v))
    L.append(f"- задачи планировщика Windows: {sv['scheduled_tasks'] or 'нет (автозапуск не установлен)'}")
    L.append("")
    L.append(f"**Задачи (лиджер):** активных {tk['active_total']}, по приоритетам {tk['by_priority']}")
    for t in tk["urgent"]:
        L.append(f"- urgent: {t['id']} — {t['title']} ({t['age_days']} дн.)")
    L.append("")
    L.append("**Очередь Бэрримора:**")
    for i in d["barrymore_inbox"] or []:
        L.append(f"- {i['file']} — статус: {i['status']}")
    L.append("")
    L.append("**Отчёты агентов:** " + ", ".join(
        f"{k}={v.get('date') or v.get('generatedAt')}" for k, v in d["reports"].items()))
    L.append("")
    L.append(f"**Штат:** v{fl.get('staff_version')} от {fl.get('staff_updated')}, "
             f"{fl.get('members_total')} человек, с рантаймом {fl.get('with_runtime')}; "
             f"реестр: {fl.get('registry_agents')}; нативные: {fl.get('native_agents')}")
    if fl.get("runtime_claimed_but_not_in_registry"):
        L.append(f"- ⚠ рантайм заявлен, но нет в реестре: {fl['runtime_claimed_but_not_in_registry']}")
    if fl.get("no_passport_file"):
        L.append(f"- ⚠ паспорт не найден: {fl['no_passport_file']}")
    return "\n".join(L)


SNAPSHOT = ROOT / "Memory" / "Barrymore" / "Briefings" / ".probe-last.json"


def compact(d: dict) -> dict:
    """Ключевые метрики для сравнения «что изменилось с прошлого раза»."""
    g, docs, tk, rp, fl = d["git"], d["docs"], d["tasks"], d["reports"], d["fleet"]
    return {
        "at": d["generated_at"],
        "head": g["head"].split(" ")[0],
        "branch": g["branch"],
        "behind": g["behind"], "ahead": g["ahead"],
        "dirty_human": g["dirty_human"],
        "version": docs["VERSION"],
        "stale_docs": sorted(c["doc"] for c in docs["version_mentions"] if c.get("stale_vs_VERSION")),
        "services_up": sorted(k for k, v in d["services"].items() if isinstance(v, dict) and v.get("up")),
        "tasks_active": tk["active_total"],
        "tasks_urgent": sorted(t["id"] for t in tk["urgent"]),
        "reports": {k: v.get("date") or v.get("generatedAt") for k, v in rp.items()},
        "native_agents": fl.get("native_agents", []),
        "members_total": fl.get("members_total"),
    }


def diff_compact(old: dict, new: dict) -> list:
    """Список изменений между двумя compact-срезами (пустой = ничего не менялось)."""
    out = []
    for k in new:
        if k == "at":
            continue
        a, b = old.get(k), new[k]
        if a == b:
            continue
        if isinstance(a, list) and isinstance(b, list):
            add, rem = sorted(set(b) - set(a)), sorted(set(a) - set(b))
            out.append(f"{k}: +{add} -{rem}")
        elif isinstance(a, dict) and isinstance(b, dict):
            ch = {x: (a.get(x), b.get(x)) for x in set(a) | set(b) if a.get(x) != b.get(x)}
            out.append(f"{k}: {ch}")
        else:
            out.append(f"{k}: {a} -> {b}")
    return out


def render_brief(d: dict) -> str:
    """8 цифр одной таблицей (для выжимки и аналитика)."""
    g, docs, sv, tk, fl, rp = d["git"], d["docs"], d["services"], d["tasks"], d["fleet"], d["reports"]
    ups = [k for k, v in sv.items() if isinstance(v, dict) and "up" in v]
    up_n = sum(1 for k in ups if sv[k]["up"])
    old_urgent = sum(1 for t in tk["urgent"] if (t.get("age_days") or 0) > 14)
    stale = [c["doc"] for c in docs["version_mentions"] if c.get("stale_vs_VERSION")]
    audits = [v["days_old"] for k, v in rp.items() if not k.startswith("_") and "days_old" in v]
    rows = [
        ("git", f"{g['branch']} · ahead {g['ahead']}/behind {g['behind']} · правок {g['dirty_human']}"),
        ("версия", f"{docs['VERSION']} · документов с устаревшей версией: {len(stale)}"),
        ("сервисы", f"{up_n}/{len(ups)} отвечают; планировщик: {len(sv['scheduled_tasks'])} задач"),
        ("задачи", f"активных {tk['active_total']} · urgent {len(tk['urgent'])} (старше 14 дн: {old_urgent})"),
        ("отчёты", f"самый свежий аудит {min(audits) if audits else '?'} дн. назад"),
        ("штат", f"{fl.get('members_total')} чел · рантайм {fl.get('with_runtime')} · нативных {len(fl.get('native_agents', []))}"),
        ("бриф", f"{rp['_morning_brief']['generatedAt']} · LLM-ошибка: {rp['_morning_brief']['llm_error']}"),
        ("очередь", f"заданий Бэрримору: {len(d['barrymore_inbox'])}"),
    ]
    return chr(10).join(f"{k:8} {v}" for k, v in rows)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--md", action="store_true")
    ap.add_argument("--fetch", action="store_true", help="git fetch перед замером")
    ap.add_argument("--brief", action="store_true", help="8 цифр одной таблицей")
    ap.add_argument("--delta", action="store_true", help="показать изменения с прошлого --snapshot")
    ap.add_argument("--snapshot", action="store_true", help="сохранить срез как точку сравнения (Briefings/.probe-last.json)")
    a = ap.parse_args()
    if a.fetch:
        sh("git", "fetch", "--prune", timeout=60)
    d = build()
    cur = compact(d)
    if a.delta:
        if SNAPSHOT.exists():
            old = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
            ch = diff_compact(old, cur)
            print(f"Изменения с {old.get('at')}:" if ch else f"Без изменений с {old.get('at')}.")
            for line in ch:
                print("- " + line)
        else:
            print("Предыдущего среза нет (первый запуск с --snapshot создаст его).")
    if a.snapshot:
        SNAPSHOT.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Срез сохранён: {SNAPSHOT.relative_to(ROOT)}")
    if a.delta or a.snapshot:
        return 0
    if a.brief:
        print(render_brief(d))
        return 0
    print(render_md(d) if a.md else json.dumps(d, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
