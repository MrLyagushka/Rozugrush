#!/usr/bin/env python3
"""Bedolaga API-ключ для Rozugrush — по инструкции настройки.

Режимы:
  --bootstrap                  сгенерировать WEB_API_DEFAULT_TOKEN (openssl rand -hex 32
                                 equivalent) и показать блок .env + шаги; сеть не нужна
  без ключа                    /health + попытка POST /tokens без авторизации;
                                 при отказе — bootstrap-инструкция
  --key KEY                    проверить ключ, показать токены, создать отдельный
                                 токен для Rozugrush (значение показывается один раз)
  --list                       только список токенов
  --revoke/--activate/--delete ID   управление токенами

Примеры (на сервере с Bedolaga):
  python scripts/get_bedolaga_key.py --bootstrap
  python scripts/get_bedolaga_key.py --key BOOTSTRAP_ТОКЕН
  python scripts/get_bedolaga_key.py http://remnawave_bot:8080 --key KEY --list
  python scripts/get_bedolaga_key.py --key KEY --revoke 2

Авторизация: X-API-Key; при 401 пробуется Authorization: Bearer (тот же ключ).
Один ключ = полный админ-доступ к Web API: отдельный токен на интеграцию,
expires_at, отзыв при утечке.
"""

import argparse
import json
import os
import secrets
import sys
import urllib.error
import urllib.request

DEFAULT_URL = "http://127.0.0.1:8080"


def request(method: str, url: str, key: str | None = None, payload: dict | None = None,
            auth: str = "header"):
    headers = {"Content-Type": "application/json"}
    if key:
        if auth == "bearer":
            headers["Authorization"] = f"Bearer {key}"
        else:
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


def print_bootstrap() -> None:
    secret = secrets.token_hex(32)  # эквивалент openssl rand -hex 32
    print("\n1. Добавь в .env Bedolaga:")
    print(
        "WEB_API_ENABLED=true\n"
        "WEB_API_HOST=0.0.0.0\n"
        "WEB_API_PORT=8080\n"
        "WEB_API_BIND=127.0.0.1\n"
        f"WEB_API_DEFAULT_TOKEN={secret}\n"
        "WEB_API_DEFAULT_TOKEN_NAME=Bootstrap Token\n"
        "WEB_API_TOKEN_HASH_ALGORITHM=sha256\n"
        "WEB_API_DOCS_ENABLED=false"
    )
    print("\n2. Перезапусти бота: docker compose up -d remnawave_bot")
    print("   (если сервис называется иначе: docker compose up -d bot)")
    print(f"\n3. Выпусти отдельный токен для Rozugrush:\n"
          f"   python scripts/get_bedolaga_key.py --key {secret}")


def print_created(base: str, body: dict) -> None:
    print(f"\n✅ API-ключ для Rozugrush (показывается РОВНО ОДИН раз):\n{body['token']}")
    print("\nДобавь в .env Rozugrush:")
    print(f"BEDOLAGA_URL={base}")
    print(f"BEDOLAGA_API_KEY={body['token']}")
    print("\nЕсли Rozugrush в Docker на том же сервере — подключи контейнер к сети")
    print("бота (external network) и используй BEDOLAGA_URL=http://remnawave_bot:8080")
    print("(порт внутренний = WEB_API_PORT; localhost внутри контейнера не работает).")
    print("\n⚠️ Один ключ = полный админ-доступ. Отдельный токен на интеграцию,")
    print("--expires при создании, --revoke ID при утече.")


def verify_key(base: str, key: str) -> str:
    for auth in ("header", "bearer"):
        status, body = request("GET", f"{base}/users?limit=1&offset=0", key=key, auth=auth)
        if status == 200:
            print(f"[GET /users] 200 — ключ принят ({'X-API-Key' if auth == 'header' else 'Bearer'})")
            return auth
        if status != 401:
            sys.exit(f"Ошибка проверки ключа: HTTP {status}: {body}")
    sys.exit(f"Ключ не принят (401): {body}")


def main() -> None:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("base_url", nargs="?", default=DEFAULT_URL,
                   help=f"базовый URL Web API (по умолчанию {DEFAULT_URL}; "
                        "в Docker-сети бота: http://remnawave_bot:8080)")
    p.add_argument("--key",
                   default=os.environ.get("BEDOLAGA_API_KEY") or os.environ.get("WEB_API_DEFAULT_TOKEN"),
                   help="существующий ключ (или env BEDOLAGA_API_KEY / WEB_API_DEFAULT_TOKEN)")
    p.add_argument("--name", default="rozugrush", help="имя нового токена")
    p.add_argument("--expires", help="expires_at нового токена, напр. 2027-01-01T00:00:00Z")
    p.add_argument("--list", action="store_true", help="только список токенов")
    p.add_argument("--bootstrap", action="store_true", help="сгенерировать bootstrap-блок .env")
    p.add_argument("--revoke", type=int, metavar="ID", help="отозвать токен")
    p.add_argument("--activate", type=int, metavar="ID", help="активировать токен")
    p.add_argument("--delete", type=int, metavar="ID", help="удалить токен")
    args = p.parse_args()
    base = args.base_url.rstrip("/")

    if args.bootstrap:
        print_bootstrap()
        return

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
        else:
            print_bootstrap()
        return

    auth = verify_key(base, args.key)

    for action, method, suffix in (
        (args.revoke, "POST", "/revoke"),
        (args.activate, "POST", "/activate"),
        (args.delete, "DELETE", ""),
    ):
        if action is not None:
            status, body = request(method, f"{base}/tokens/{action}{suffix}", key=args.key, auth=auth)
            print(f"[{method} /tokens/{action}{suffix}] {status}: {body}")
            return

    status, body = request("GET", f"{base}/tokens", key=args.key, auth=auth)
    print(f"[GET /tokens] {status}")
    if status != 200:
        sys.exit(f"Не удалось получить список токенов: {body}")
    for t in body:
        print(f"  #{t['id']} {t['name']} prefix={t['prefix']} active={t['is_active']} "
              f"expires={t.get('expires_at')} last_used={t.get('last_used_at')} "
              f"ip={t.get('last_used_ip')}")
    if args.list:
        return

    payload = {"name": args.name, "description": "Rozugrush giveaway bot"}
    if args.expires:
        payload["expires_at"] = args.expires
    status, body = request("POST", f"{base}/tokens", key=args.key, payload=payload, auth=auth)
    print(f"[POST /tokens] {status}")
    if status == 201 and isinstance(body, dict) and body.get("token"):
        print_created(base, body)
    else:
        sys.exit(f"Не удалось создать токен: {body}")


if __name__ == "__main__":
    main()
