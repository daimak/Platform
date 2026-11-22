# -*- coding: utf-8 -*-
"""Добытчик базы бизнес-лидов с OLX.uz (автосервисы, разборки, мойки и т.п.).

Несколько запросов × страницы → карточки (title, price, url, район, дата) →
CSV для разовой продажи. Только публичные карточки выдачи, без авторизации.

Запуск:
  py tools/olx_leads_base.py                       # дефолтные запросы, по 3 страницы
  py tools/olx_leads_base.py --out путь.csv --pages 4
"""
import argparse
import csv
import re
import sys
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"}

QUERIES = ["автосервис", "разборки", "автозапчасти опт", "шиномонтаж", "автомойка", "эвакуатор"]
CARD = 'div[data-cy="l-card"]'


def fetch_query(query, pages):
    out = []
    for page in range(1, pages + 1):
        url = f"https://www.olx.uz/list/q-{requests.utils.quote(query)}/?page={page}"
        try:
            r = requests.get(url, headers=UA, timeout=15)
            r.raise_for_status()
        except Exception as e:
            print(f"  [skip] '{query}' стр.{page}: {e}")
            continue
        soup = BeautifulSoup(r.text, "html.parser")
        found = 0
        for card in soup.select(CARD):
            t_el = card.select_one("h4") or card.select_one("[data-testid='ad-card-title']")
            link_el = card.select_one("a[href]")
            if not t_el or not link_el:
                continue
            price_el = card.select_one("[data-testid='ad-price']")
            loc_el = card.select_one("[data-testid='location-date']")
            out.append({
                "query": query,
                "title": t_el.get_text(" ", strip=True),
                "price": price_el.get_text(strip=True) if price_el else "",
                "location": loc_el.get_text(" ", strip=True) if loc_el else "",
                "url": link_el["href"] if link_el["href"].startswith("http")
                       else "https://www.olx.uz" + link_el["href"],
            })
            found += 1
        print(f"  '{query}' стр.{page}: +{found}")
        if not found:
            break
        time.sleep(1.0)
    return out


def dedup(rows):
    seen, out = set(), []
    for r in rows:
        if r["url"] in seen:
            continue
        seen.add(r["url"])
        out.append(r)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None, help="путь CSV (по умолчанию Workspace/private/proposals/...)")
    ap.add_argument("--pages", type=int, default=3, help="страниц на запрос (по умолчанию 3)")
    args = ap.parse_args()

    rows = []
    for q in QUERIES:
        print(f"— запрос '{q}' —")
        rows += fetch_query(q, args.pages)
    rows = dedup(rows)
    print(f"итого уникальных карточек: {len(rows)}")

    if not args.out:
        out = Path(__file__).resolve().parent.parent / "Workspace" / "private" / "proposals" / "2026-11-08" / "olx-leads-base.csv"
    else:
        out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8-sig") as f:  # BOM — Excel поймёт кириллицу
        w = csv.DictWriter(f, fieldnames=["query", "title", "price", "location", "url"])
        w.writeheader()
        w.writerows(rows)
    print(f"CSV: {out}")


if __name__ == "__main__":
    main()
