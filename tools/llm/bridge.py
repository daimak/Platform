#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Мост между тремя «мозгами» поместья (ADR-005: всё есть инструмент, stdlib).

  python -I tools/llm/bridge.py status                      # здоровье трёх каналов
  python -I tools/llm/bridge.py free "вопрос" [-m МОДЕЛЬ]   # FreeLLMAPI, шлюз :31415 (329 моделей, бесплатно)
  python -I tools/llm/bridge.py claude "вопрос" [-a АГЕНТ]  # Claude Code headless, режим plan (только чтение)
  python -I tools/llm/bridge.py free -f task.md --json      # промпт из файла, ответ для машины
  python -I tools/llm/bridge.py free -m gpt-5.4-nano "…"    # при 503 сам переходит на рабочую модель

Третья сила — z.ai (GLM) — это сама живая сессия ZCode, её зовут не отсюда, а через Agent
(.zcode/agents/*.md). Маршрутизация «кто о чём думает» — Docs/THREE-BRAINS.md.

Свойства: ключ шлюза читается из Workspace/.env и никогда не печатается; `claude` вызывается
с `--permission-mode plan` (не пишет файлы) и бюджетом `--max-budget-usd`; секретоподобные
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
    """Убирает блоки <think>…</think> и префикс «Here's a thinking process:» (reasoning-модели шлюза)."""
    text = re.sub(r"<think>.*?(</think>|$)", "", text or "", flags=re.S).strip()
    if text.startswith("Here's a thinking process"):
        parts = [p for p in text.split("\n\n") if p.strip()]
        text = parts[-1].strip() if len(parts) > 1 else ""
    return text


def mask(text: str) -> str:
    return re.sub(r"\b(freellmapi-[A-Za-z0-9_\-]{4})[A-Za-z0-9_\-]+", r"\1…", text or "")


def freellm(prompt: str, model: str, max_tokens: int, timeout: int) -> dict:
    env = load_env()
    key = env.get("FREE_LLM_API_KEY", "")
    base = env.get("FREE_LLM_BASE_URL", "http://localhost:31415/v1").rstrip("/")
    if not key:
        return {"error": "нет FREE_LLM_API_KEY в Workspace/.env"}
    body = json.dumps({"model": model, "max_tokens": max_tokens,
                       "messages": [{"role": "user", "content": prompt}]}).encode()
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
    return {"brain": "freellmapi", "model": data.get("model", model), "sec": round(time.time() - t, 1),
            "text": mask(strip_think((ch.get("message") or {}).get("content", "")))}


def freellm_any(prompt: str, model: str, max_tokens: int, timeout: int) -> dict:
    """Заданная модель, при исчерпании — по списку FALLBACK_MODELS."""
    order = ([model] if model and model != "auto" else []) + [m for m in FALLBACK_MODELS if m != model]
    last = {}
    for m in order:
        last = freellm(prompt, m, max_tokens, timeout)
        if not last.get("error"):
            if m != (order[0] if order else m):
                last["fallback_from"] = order[0]
            return last
        if "503" not in last["error"] and "exhausted" not in last["error"]:
            return last
    last["error"] = "все модели исчерпаны (%d попыток): %s" % (len(order), last.get("error", "")[:120])
    return last


def claude(prompt: str, agent: str, model: str, budget: float, timeout: int) -> dict:
    if not CLAUDE.exists():
        return {"error": "Claude Code не найден: %s" % CLAUDE}
    cmd = [str(CLAUDE), "-p", prompt, "--output-format", "json",
           "--permission-mode", "plan", "--max-budget-usd", str(budget)]
    if agent:
        cmd += ["--agent", agent]
    if model:
        cmd += ["--model", model]
    t = time.time()
    try:
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"error": "тайм-аут %s с" % timeout}
    out = r.stdout.strip()
    i = out.find("{")
    try:
        data = json.loads(out[i:]) if i >= 0 else {}
    except json.JSONDecodeError:
        data = {}
    if not data.get("result"):
        return {"error": mask((data.get("subtype") or r.stderr.strip() or out)[:400] or "пустой ответ")}
    u = data.get("usage") or {}
    return {"brain": "claude", "model": model or "auto", "agent": agent or "-", "sec": round(time.time() - t, 1),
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


def main() -> int:
    ap = argparse.ArgumentParser(description="Мост между тремя мозгами поместья")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    for name in ("free", "claude"):
        s = sub.add_parser(name)
        s.add_argument("prompt", nargs="?")
        s.add_argument("-f", "--file", help="промпт из файла")
        s.add_argument("--json", action="store_true")
        s.add_argument("--timeout", type=int, default=300)
        s.add_argument("--model", "-m", default="")
        if name == "free":
            s.add_argument("--max-tokens", type=int, default=2000)
        else:
            s.add_argument("--agent", "-a", default="")
            s.add_argument("--budget", type=float, default=0.5)
    a = ap.parse_args()
    if a.cmd == "status":
        print(json.dumps(status(), ensure_ascii=False, indent=2))
        return 0
    prompt = Path(a.file).read_text(encoding="utf-8") if a.file else (a.prompt or "")
    if not prompt:
        print("Нужен промпт: текст или -f файл", file=sys.stderr)
        return 2
    res = (freellm_any(prompt, a.model, a.max_tokens, a.timeout) if a.cmd == "free"
           else claude(prompt, a.agent, a.model, a.budget, a.timeout))
    print(json.dumps(res, ensure_ascii=False, indent=2) if a.json else (res.get("text") or "ОШИБКА: " + res.get("error", "?")))
    return 1 if res.get("error") else 0


if __name__ == "__main__":
    raise SystemExit(main())
