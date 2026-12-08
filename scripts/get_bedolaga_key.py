#!/usr/bin/env python3
"""Получение API-ключа Bedolaga для Rozugrush.

Первый ключ (bootstrap): задай WEB_API_DEFAULT_TOKEN=<случайная строка> в .env
Bedolaga и перезапусти его — это значение станет API-ключом (X-API-Key).
POST /tokens требует уже существующий ключ, поэтому без него скрипт покажет
диагностику и предложит значение для bootstrap.

Запуск (python3 есть в venv проекта или через nix-shell -p python3):
  python scripts/get_bedolaga_key.py http://HOST:8080
  python scripts/get_bedolaga_key.py http://HOST:8080 --key СУЩЕСТВУЮЩИЙ_КЛЮЧ
  python scripts/get_bedolaga_key.py http://HOST:8080 --key KEY --list
"""

import argparse
import json
import os
import secrets
import sys
import urllib.error
import urllib.request


def request(method: str, url: str, key: str | None = None, payload: dict | None = None):
    headers = {"Content-Type": "application/json"}
    if key:
        headers["X-API-Key"] = key
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = resp.read().decode()
            return resp.status, json.loads(body) if body else None
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        try:
            return e.code, json.loads(body)
        except ValueError:
            return e.code, body[:300]
    except (urllib.error.URLError, OSError) as e:
        return None, str(e)


def print_created(base: str, body: dict) -> None:
    print(f"\n✅ API-ключ для Rozugrush (показывается один раз):\n{body['token']}")
    print("\nДобавь в .env Rozugrush:")
    print(f"BEDOLAGA_URL={base}")
    print(f"BEDOLAGA_API_KEY={body['token']}")


def main() -> None:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("base_url", help="базовый URL Web API Bedolaga, напр. http://1.2.3.4:8080")
    p.add_argument(
        "--key",
        default=os.environ.get("BEDOLAGA_API_KEY") or os.environ.get("WEB_API_DEFAULT_TOKEN"),
        help="существующий API-ключ (или env BEDOLAGA_API_KEY / WEB_API_DEFAULT_TOKEN)",
    )
    p.add_argument("--name", default="rozugrush", help="имя нового токена (по умолчанию rozugrush)")
    p.add_argument("--list", action="store_true", help="только показать список токенов")
    args = p.parse_args()
    base = args.base_url.rstrip("/")

    status, body = request("GET", f"{base}/health")
    print(f"[GET /health] {status}: {body}")
    if status is None:
        sys.exit(f"Сервер недоступен: {body}")

    if not args.key:
        print("\nКлюч не задан. Пробую создать токен без авторизации...")
        status, body = request("POST", f"{base}/tokens", payload={"name": args.name})
        print(f"[POST /tokens без ключа] {status}: {body}")
        if status == 201 and isinstance(body, dict) and body.get("token"):
            print_created(base, body)
            return
        suggestion = secrets.token_urlsafe(32)
        print("\nКак получить первый ключ (bootstrap):")
        print(f"1. В .env Bedolaga добавь: WEB_API_DEFAULT_TOKEN={suggestion}")
        print("2. Перезапусти Bedolaga — ключ зарегистрируется как 'Bootstrap Token'.")
        print(f"3. Запусти скрипт ещё раз: --key {suggestion}")
        print("   (или экспортируй BEDOLAGA_API_KEY и запусти без --key)")
        return

    status, body = request("GET", f"{base}/tokens", key=args.key)
    print(f"[GET /tokens] {status}")
    if status != 200:
        sys.exit(f"Ключ не принят: {body}")
    for t in body:
        print(f"  #{t['id']} {t['name']} prefix={t['prefix']} active={t['is_active']}")
    if args.list:
        return

    status, body = request(
        "POST",
        f"{base}/tokens",
        key=args.key,
        payload={"name": args.name, "description": "Rozugrush giveaway bot"},
    )
    print(f"[POST /tokens] {status}")
    if status == 201 and isinstance(body, dict) and body.get("token"):
        print_created(base, body)
    else:
        sys.exit(f"Не удалось создать токен: {body}")


if __name__ == "__main__":
    main()
