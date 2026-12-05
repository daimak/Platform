#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Мост между тремя «мозгами» поместья (ADR-005: всё есть инструмент, stdlib).

  python -I tools/llm/bridge.py status                      # здоровье трёх каналов
  python -I tools/llm/bridge.py free "вопрос" [-m МОДЕЛЬ]   # FreeLLMAPI, шлюз :31415 (329 моделей, бесплатно)
  python -I tools/llm/bridge.py claude "вопрос" [-a АГЕНТ]  # Claude Code headless, режим plan (только чтение)
  python -I tools/llm/bridge.py free -f task.md --json      # промпт из файла, ответ для машины
  python -I tools/llm/bridge.py free -m gpt-5.4-nano "…"    # при 503 сам переходит на рабочую модель
  python -I tools/llm/bridge.py staff                        # штат: у кого через какую силу есть мозг
  python -I tools/llm/bridge.py free -a senku -f задача.md   # помощник из штата на мозгах FreeLLMAPI (бесплатно)
  python -I tools/llm/bridge.py free -a franklin -f a.md b.md --task "выжимка в 3 пункта"   # большие объёмы

Третья сила — z.ai (GLM) — это сама живая сессия ZCode, её зовут не отсюда, а через Agent
(.zcode/agents/*.md). Маршрутизация «кто о чём думает» — Docs/THREE-BRAINS.md.

Свойства: ключ шлюза читается из Workspace/.env и никогда не печатается; `claude` вызывается
с `--permission-mode plan` (не пишет файлы), бюджетом `--max-budget-usd` и без Agent/Bash/Edit/Write;
один запуск — один вопрос с точными путями файлов; ответ возвращается вместе с session_id; секретоподобные
значения в ответе маскируются.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "barrymore"))

from ai_usage import record_request  # noqa: E402

CLAUDE = Path.home() / ".local" / "bin" / ("claude.exe" if os.name == "nt" else "claude")
DEFAULT_MODEL = "openai-gpt-oss-20b"
# Шлюз отдаёт 503 «All models exhausted», если у провайдера модели нет ключа: пробуем по порядку.
# Проверка 05.12.2026 (Workspace/analytics/freellm-working-models.json): из 329 моделей отвечает лишь
# несколько (gpt-oss, ministral/codestral, Claude Haiku 4.5, qwen3.8-27b), остальные — 503. Шлюз — роутер:
# в ответе может стоять другая модель, чем в запросе, и иногда сыплет рассуждения («The user says…»).
FALLBACK_MODELS = ["openai-gpt-oss-20b", "ministral-14b", "claude-haiku-4-5", "qwen3.8-27b"]

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def load_env() -> dict:
    """Workspace/.env → dict (ключи в вывод не попадают)."""
    env = {}
    p = ROOT / "Workspace" / ".env"
    if not p.exists():
        return env
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.removeprefix("export ").split("=", 1)
        env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def strip_think(text: str) -> str:
    """Убирает блоки <think>…</think>, префикс «Here's a thinking process:» и черновые размышления
    шлюза перед `## ВЫЖИМКА` (ответ помощника всегда начинается с этого заголовка)."""
    text = re.sub(r"<think>.*?(</think>|$)", "", text or "", flags=re.S).strip()
    if text.startswith("Here's a thinking process"):
        parts = [p for p in text.split("\n\n") if p.strip()]
        text = parts[-1].strip() if len(parts) > 1 else ""
    i = text.rfind("## ВЫЖИМКА")
    if i > 0:
        text = text[i:].strip()
    return text


def mask(text: str) -> str:
    return re.sub(r"\b(freellmapi-[A-Za-z0-9_\-]{4})[A-Za-z0-9_\-]+", r"\1…", text or "")


def log_usage(provider_id: str, model: str, input_tokens, output_tokens, cost_usd, purpose: str, summary: str) -> None:
    """Метаданные вызова — в журнал AI-Usage (остров AI Sandbox). Тексты промптов не пишутся (ADR-003).
    Сбой журнала не должен ломать вызов. Неизвестное остаётся пустым, а не нулём."""
    usage = {k: v for k, v in (("input_tokens", input_tokens), ("output_tokens", output_tokens)) if v is not None}
    cost = {"amount": cost_usd, "currency": "USD", "source": "provider_response"} if cost_usd is not None else None
    try:
        record_request(provider_id, model or "unknown", usage or None, cost, purpose, summary)
    except (OSError, ValueError) as error:
        print("[bridge] usage не записан в AI-Usage журнал: %s" % error, file=sys.stderr)


def staff_passport(name: str) -> str:
    """Текст паспорта сотрудника (Memory/Agents/<Имя>.md) как системный промпт; адреса маскируются."""
    target = name.lower()
    for p in sorted((ROOT / "Memory" / "Agents").glob("*.md")):
        if p.stem.lower() == target:
            text = p.read_text(encoding="utf-8")
            return re.sub(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?", "<IP>", text)
    return ""


STAFF_RULES = """


## Правила помощника на подхвате (обязательны)
- Ты работаешь по заданию лидера задачи (в проекте — Леонардо да Винчи, командир проекта, носитель Золотой пайцзы Sovereign).
- Ты получаешь только текст. Ничего не выполняй, не обращайся к системе, не выдумывай факты: нет данных — пиши «нет данных».
- Не приводи адреса, имена хостов, токены и пароли, даже если они встретились в задании.
- Формат ответа: СНАЧАЛА `## ВЫЖИМКА` (до 8 строк, сухие факты), затем `---` и `## ПОДРОБНО`.
- Задание выходит за твой мандат по паспорту — скажи об этом в выжимке и всё равно сделай, что умеешь.
- Это командная работа (протокол Memory/Agents/TEAMWORK.md). Не хватает знаний, данных или полномочий — не отказывайся и не выдумывай: сделай, что умеешь, и напиши поимённо, у кого из штата спросишь (лидер задачи → Соломон / Бэрримор → Дмитрий). Должности и фамилии — только из паспорта и задания; чужих ролей («PM», «DevOps», «QA») не придумывай."""


def freellm(prompt: str, model: str, max_tokens: int, timeout: int, system: str = "") -> dict:
    env = load_env()
    key = env.get("FREE_LLM_API_KEY", "")
    base = env.get("FREE_LLM_BASE_URL", "http://localhost:31415/v1").rstrip("/")
    if not key:
        return {"error": "нет FREE_LLM_API_KEY в Workspace/.env"}
    messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
    body = json.dumps({"model": model, "max_tokens": max_tokens, "messages": messages}).encode()
    req = urllib.request.Request(base + "/chat/completions", data=body, headers={
        "Authorization": "Bearer " + key, "Content-Type": "application/json"})
    t = time.time()
    try:
        data = json.load(urllib.request.urlopen(req, timeout=timeout))
    except urllib.error.HTTPError as e:
        return {"error": "HTTP %s: %s" % (e.code, mask(e.read().decode("utf-8", "replace")[:300]))}
    except Exception as e:  # шлюз не запущен / тайм-аут
        return {"error": "%s: %s" % (type(e).__name__, str(e)[:200])}
    ch = (data.get("choices") or [{}])[0]
    u = data.get("usage") if isinstance(data.get("usage"), dict) else {}
    log_usage("freellmapi", data.get("model", model), u.get("prompt_tokens", u.get("input_tokens")),
              u.get("completion_tokens", u.get("output_tokens")), None, "Bridge free", "ответ получен")
    return {"brain": "freellmapi", "model": data.get("model", model), "sec": round(time.time() - t, 1),
            "text": mask(strip_think((ch.get("message") or {}).get("content", "")))}


def freellm_any(prompt: str, model: str, max_tokens: int, timeout: int, system: str = "") -> dict:
    """Заданная модель, при исчерпании — по списку FALLBACK_MODELS."""
    order = ([model] if model and model != "auto" else []) + [m for m in FALLBACK_MODELS if m != model]
    last = {}
    for m in order:
        last = freellm(prompt, m, max_tokens, timeout, system)
        if not last.get("error"):
            if m != (order[0] if order else m):
                last["fallback_from"] = order[0]
            return last
        if not any(s in last["error"] for s in ("503", "exhausted", "429", "rate_limit")):
            return last
    last["error"] = "все модели исчерпаны (%d попыток): %s" % (len(order), last.get("error", "")[:120])
    return last


def claude(prompt: str, agent: str, model: str, budget: float, timeout: int) -> dict:
    if not CLAUDE.exists():
        return {"error": "Claude Code не найден: %s" % CLAUDE}
    cmd = [str(CLAUDE), "-p", prompt, "--output-format", "json",
           "--permission-mode", "plan", "--max-budget-usd", str(budget),
           # без субагентов: размытый вопрос 05.12 разошёлся по фоновым Agent и съел бюджет без ответа
           "--disallowedTools", "Agent,Bash,Edit,Write"]
    # меньше накладных токенов на старте: без MCP-серверов и навыков (замер 05.12: ~22k → ~8k токенов на пустой вопрос)
    cmd += ["--strict-mcp-config", "--disable-slash-commands"]
    if agent:
        cmd += ["--agent", agent]
    else:
        cmd += ["--tools", "Read,Grep,Glob"]  # мосту нужно только чтение; у субагента набор задан его паспортом
    if model:
        cmd += ["--model", model]
    t = time.time()
    # Дочерний Claude Code должен идти под собственным входом, а не под адресом/токеном/моделью родителя:
    # из сессии на Z.ai (ANTHROPIC_BASE_URL) он молча ушёл бы в GLM и расход записался бы не туда.
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_MODEL")}
    try:
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return {"error": "тайм-аут %s с" % timeout}
    out = r.stdout.strip()
    i = out.find("{")
    try:
        data = json.loads(out[i:]) if i >= 0 else {}
    except json.JSONDecodeError:
        data = {}
    u = data.get("usage") or {}
    # пишем и неудачные запуски: оборванный по бюджету вызов тоже стоит денег (запуск 05.12 — 1,61 $ без ответа)
    if data:
        log_usage("claude-code", model or "auto", u.get("input_tokens"), u.get("output_tokens"),
                  data.get("total_cost_usd"), "Bridge claude",
                  "ответ получен" if data.get("result") else "без ответа: %s" % mask(str(data.get("subtype") or "?"))[:80])
    if not data.get("result"):
        return {"error": mask((data.get("subtype") or r.stderr.strip() or out)[:400] or "пустой ответ"),
                "session_id": data.get("session_id"), "cost_usd": data.get("total_cost_usd")}
    return {"brain": "claude", "model": model or "auto", "agent": agent or "-", "sec": round(time.time() - t, 1),
            "session_id": data.get("session_id"),
            "cost_usd": data.get("total_cost_usd"), "input_tokens": u.get("input_tokens"),
            "output_tokens": u.get("output_tokens"), "text": mask((data.get("result") or "").strip())}


def status() -> dict:
    env = load_env()
    out = {"freellmapi": {"key": bool(env.get("FREE_LLM_API_KEY"))}, "claude": {"exe": CLAUDE.exists()},
           "zai": {"note": "живая сессия ZCode; зовётся через Agent (.zcode/agents/*.md)"}}
    try:
        req = urllib.request.Request("http://127.0.0.1:31415/health")
        urllib.request.urlopen(req, timeout=5)
        out["freellmapi"]["gateway"] = "up"
    except Exception:
        out["freellmapi"]["gateway"] = "down"
    if env.get("FREE_LLM_API_KEY") and out["freellmapi"]["gateway"] == "up":
        try:
            req = urllib.request.Request(env.get("FREE_LLM_BASE_URL", "http://localhost:31415/v1").rstrip("/") + "/models",
                                         headers={"Authorization": "Bearer " + env["FREE_LLM_API_KEY"]})
            out["freellmapi"]["models"] = len(json.load(urllib.request.urlopen(req, timeout=15)).get("data", []))
        except Exception as e:
            out["freellmapi"]["models"] = "ERR %s" % type(e).__name__
    wl = ROOT / "Workspace" / "analytics" / "freellm-working-models.json"
    if wl.exists():
        try:
            w = json.loads(wl.read_text(encoding="utf-8"))
            out["freellmapi"]["working_checked"] = w.get("checked_at")
            out["freellmapi"]["working"] = w.get("working")
        except Exception:
            pass
    if CLAUDE.exists():
        try:
            out["claude"]["version"] = subprocess.run([str(CLAUDE), "--version"], capture_output=True, text=True,
                                                      timeout=20).stdout.strip()[:60]
        except Exception:
            out["claude"]["version"] = "?"
    return out


def staff() -> list:
    """Штат для делегирования: паспорт + где у сотрудника есть мозг."""
    claude_dir = ROOT / ".claude" / "agents"
    zcode_dir = ROOT / ".zcode" / "agents"
    skip = {"README", "STAFF-TABLE", "PAIZA-LEONARDO", "PAIZA-NEUMANN", "Solomon-journal", "Maelstorm"}  # Maelstorm — уволен 05.12
    rows = []
    for p in sorted((ROOT / "Memory" / "Agents").glob("*.md")):
        if p.stem in skip:
            continue
        n = p.stem.lower()
        first = next((l.lstrip("# ").strip() for l in p.read_text(encoding="utf-8").splitlines() if l.strip()), "")
        rows.append({"id": n, "passport": first[:70], "freellmapi": True,
                     "claude": (claude_dir / (n + ".md")).exists(), "zcode": (zcode_dir / (n + ".md")).exists()})
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description="Мост между тремя мозгами поместья")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("staff")
    for name in ("free", "claude"):
        s = sub.add_parser(name)
        s.add_argument("prompt", nargs="?")
        s.add_argument("-f", "--file", nargs="+", help="файлы с материалом (по вызову на каждый)")
        s.add_argument("--task", default="", help="инструкция к материалу из -f; без неё каждый файл — готовый промпт")
        s.add_argument("--json", action="store_true")
        s.add_argument("--timeout", type=int, default=300)
        s.add_argument("--model", "-m", default="")
        s.add_argument("--agent", "-a", default="", help="free: сотрудник штата (паспорт — системный промпт); claude: субагент Claude Code")
        if name == "free":
            s.add_argument("--max-tokens", type=int, default=2000)
        else:
            s.add_argument("--budget", type=float, default=0.5)
    a = ap.parse_args()
    if a.cmd == "status":
        print(json.dumps(status(), ensure_ascii=False, indent=2))
        return 0
    if a.cmd == "staff":
        for r in staff():
            print("%-11s freellmapi:%-5s claude:%-5s zcode:%-5s %s" % (
                r["id"], r["freellmapi"], r["claude"], r["zcode"], r["passport"]))
        return 0
    system = staff_passport(a.agent) + STAFF_RULES if (a.cmd == "free" and a.agent) else ""
    if a.cmd == "free" and a.agent and not system[:-len(STAFF_RULES)]:
        print("Нет паспорта сотрудника: %s (список: bridge.py staff)" % a.agent, file=sys.stderr)
        return 2
    if a.cmd == "claude" and a.agent:
        system = ""
    files = [Path(f) for f in (a.file or [])]
    missing = [str(f) for f in files if not f.exists()]
    if missing:
        print("Нет файла: %s" % ", ".join(missing), file=sys.stderr)
        return 2
    if files:
        parts = [(a.task + "\n\n--- Материал ---\n" if a.task else "") + f.read_text(encoding="utf-8") for f in files]
    else:
        parts = [a.prompt] if a.prompt else []
    if not parts:
        print("Нужен промпт: текст, -f файл(ы) [--task инструкция]", file=sys.stderr)
        return 2
    if a.cmd == "free":
        results = [freellm_any(p, a.model, a.max_tokens, a.timeout, system) for p in parts]
    else:
        res = claude("\n\n".join(parts), a.agent, a.model, a.budget, a.timeout)
        results = [res]
    failed = [r for r in results if r.get("error")]
    if a.json:
        out = results[0] if len(results) == 1 else results
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        for i, r in enumerate(results):
            if len(results) > 1:
                print("\n===== %s =====" % (files[i] if files else "часть %d" % (i + 1)))
            print(r.get("text") or "ОШИБКА: " + r.get("error", "?"))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
